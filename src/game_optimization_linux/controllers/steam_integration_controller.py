"""One asynchronous LXB-based Steam connection."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import logging
import os
import time

from ..config import STATE_DIR
from ..models import Launcher
from ..services.host_bootstrap import bootstrap_flatpak_host_components, host_home_directory
from ..services.steam_integration import SteamIntegration, SteamIntegrationError
from ..services.steam_integration import resolve_target

logger = logging.getLogger(__name__)


class SteamIntegrationController:
    def __init__(self, app, service=None):
        self.app = app
        self.service = service or SteamIntegration(STATE_DIR / "steam-integration", home=host_home_directory(),
                                                   recover_on_init=False)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="steam-integration")
        self.future = None
        self.game_id = ""
        self.cache = {}
        self.checked = {}
        self.results = {}
        self.refresh = None
        self.operation = ""
        self.selected_accounts = {}

    def _drain(self):
        if self.refresh is not None:
            game_id, future = self.refresh
            if future.done():
                try:
                    self.cache[game_id] = future.result()
                except Exception as error:
                    self.cache[game_id] = {**self.cache.get(game_id, {}), "kind": "unknown",
                                           "error": str(error)}
                self.checked[game_id] = time.monotonic()
                self.refresh = None

        if self.future is None or not self.future.done():
            return
        game_id, action = self.game_id, self.operation
        result = self.results.get(game_id, {})
        try:
            completed = self.future.result()
            if action == "restart":
                result = {**result, "restartSource": "", "restartError": ""}
            else:
                status, source, closed = completed
                self.cache[game_id] = status
                self.checked[game_id] = time.monotonic()
                result = {"success": True, "lastAction": action, "steamClosed": closed,
                          "restartSource": source}
                if status.get("selectedAccount"):
                    self.selected_accounts[game_id] = status["selectedAccount"]
        except Exception as error:
            if action == "restart":
                logger.exception("Steam connection failed: game=%s stage=restart", game_id)
                result = {**result, "restartError": str(error)}
            else:
                result = {"success": False, "lastAction": action, "operationError": str(error)}
                self.checked.pop(game_id, None)
        self.results[game_id] = result
        self.future = None
        self.operation = ""

    def status(self, game_id):
        self._drain()
        game = self.app._resolve_game(game_id, show_error=False)
        if game is None or game.launcher is not Launcher.STEAM:
            return {"kind": "unsupported", "busy": False}
        if (self.future is None and self.refresh is None
                and time.monotonic() - self.checked.get(game_id, float("-inf")) > 5):
            self.refresh = game_id, self.executor.submit(self._status, game,
                                                         account_id=self.selected_accounts.get(game_id, ""))
        result = self.results.get(game_id, {}).copy()
        can_restart = bool(result.pop("restartSource", ""))
        return {**self.cache.get(game_id, {"kind": "checking"}), **result, "canRestart": can_restart,
                "busy": self.future is not None,
                "operation": self.operation if game_id == self.game_id else ""}

    def _status(self, game, *, target=None, account_id=""):
        runner = self.app._runner_integration
        source = "Steam Flatpak" if game.launcher_variant == "flatpak" or game.data_source == "Steam Flatpak" else "Steam"
        app_id = str(game.steam_app_id)
        data = self.service.status(app_id, game.library_path, source, runner.path)
        accounts = data.get("accounts", [])
        # A unique MostRecent omits the chooser list, but does not override our selection.
        if target is not None or account_id:
            data = self.service.status(app_id, game.library_path, source, runner.path,
                                       target=target, account_id=account_id)
        selected_target = data.get("target")
        record = data.get("record")
        return {"kind": data["kind"], "raw": data.get("raw", ""), "error": data.get("error", ""),
                "accounts": accounts, "selectedAccount": selected_target.account_id if selected_target else "",
                "canRestore": bool(record and selected_target and record.localconfig == str(selected_target.localconfig)),
                "runnerInstalled": runner.status().installed,
                "command": runner.steam_command(str(game.steam_app_id))}

    def submit(self, game_id, action, confirmed, account_id=""):
        self._drain()
        game = self.app._resolve_game(game_id, show_error=False)
        if (confirmed is not True or self.future is not None or game is None
                or game.launcher is not Launcher.STEAM):
            return False
        if action in {"apply", "restore"}:
            self.future = self.executor.submit(self._change, game, action, account_id)
        elif action == "restart":
            source = self.results.get(game_id, {}).get("restartSource")
            if not source:
                return False
            self.future = self.executor.submit(self.service.start_steam, source, silent=False)
        else:
            return False
        self.game_id, self.operation = game_id, action
        return True

    def _change(self, game, action, account_id=""):
        # Directory flock also excludes a second GameOpti process.
        directory = self.service.state_dir
        stage = "lock"
        descriptor = None
        app_id = str(game.steam_app_id)
        try:
            directory.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise SteamIntegrationError("Another GameOpti Steam operation is running") from error
            source = "Steam Flatpak" if game.launcher_variant == "flatpak" or game.data_source == "Steam Flatpak" else "Steam"
            stage = "resolve_account"
            target = resolve_target(game.library_path, source, self.service.home, account_id=account_id)
            logger.info("Steam %s app=%s stage=%s target=%s", action, app_id, stage, target.localconfig)
            sandboxed = target.flatpak
            if sandboxed:
                source = "Steam Flatpak"
            libraries = {g.library_path for g in self.app._domain_games.values() if g.library_path is not None}
            runner = self.app._runner_integration
            stage = "preflight"
            if action == "apply":
                bootstrap_flatpak_host_components()
                self.service.assert_runner_access(runner.path, flatpak=sandboxed)
                if not runner.path.is_file() or not os.access(runner.path, os.X_OK):
                    raise SteamIntegrationError(f"GameOpti's runner is missing: {runner.path}")
            else:
                record = self.service.record(app_id)
                if not record or record.localconfig != str(target.localconfig) or record.account_id != target.account_id:
                    raise SteamIntegrationError("There is no record of what GameOpti changed for this Steam account")
            state = self.service.steam_state(source, libraries)
            if state["games"] or state["downloads"]:
                raise SteamIntegrationError("Close running games and finish Steam downloads before setup")
            # Explicit confirmation in either UI authorizes graceful shutdown,
            # never kill, permission changes, or termination of a game.
            if state["running"]:
                stage = "shutdown"
                self.service.close_steam(source, libraries)
                logger.info("Steam %s app=%s stage=%s complete", action, app_id, stage)
            # Recovery may restore a prior write: it too must happen offline.
            stage = "recover"
            self.service.recover()
            stage = "apply" if action == "apply" else "restore"
            if action == "apply":
                expected = self.service.apply(app_id, game.library_path, source, runner.path,
                                              take_over=False, target=target).applied
            else:
                expected = self.service.restore(app_id, game.library_path, source, target=target)
            stage = "readback"
            result = self._status(game, target=target)
            if result["error"]:
                raise SteamIntegrationError(result["error"])
            if result["raw"] != (expected or "") or (action == "apply" and result["kind"] != "lxb"):
                raise SteamIntegrationError("The Steam Launch Options write could not be verified")
            logger.info("Steam %s app=%s stage=%s verified", action, app_id, stage)
            return result, source, state["running"]
        except Exception:
            logger.exception("Steam %s failed: app=%s stage=%s", action, app_id, stage)
            raise
        finally:
            if descriptor is not None:
                os.close(descriptor)

    def shutdown(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
