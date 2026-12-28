"""Asynchronous bridge to the native Steam SquashFS helper."""

from concurrent.futures import ThreadPoolExecutor
from configparser import ConfigParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PySide6.QtCore import QObject, Signal, Slot

from ..models import Launcher
from ..services.host_bootstrap import _atomic_install, host_home_directory
from ..services.host_packages import host_distribution, install_command, package_name
from ..services.steam_launch import uses_flatpak_steam


def bundled_archive_arguments():
    if not os.environ.get("FLATPAK_ID") or not os.access("/app/bin/mksquashfs", os.X_OK):
        return []
    info = ConfigParser(interpolation=None)
    with open("/.flatpak-info", encoding="utf-8") as file:
        info.read_file(file)
    name = info["Application"]["name"]
    instance = info["Instance"]
    return ["--archive-ref", f"app/{name}/{instance['arch']}/{instance['branch']}",
            "--archive-commit", instance["app-commit"]]


def invoke(action, path=""):
    helper = Path(__file__).parent.parent / "services/squashfs_host.py"
    if os.environ.get("FLATPAK_ID"):
        target = host_home_directory() / ".local/share/game-optimization-linux/bin/squashfs-host.py"
        _atomic_install(helper, target, {})
        command = ["flatpak-spawn", "--host", "python3", str(target)]
    else:
        # Keep the helper's directory off sys.path. Our compression.py would
        # otherwise shadow Python's standard-library compression package.
        command = [sys.executable, "-P", str(helper)]
    arguments = [action, str(path), *bundled_archive_arguments()] if path else [action]
    timeout = 15 if action in {"status", "tools"} else None
    result = subprocess.run([*command, *arguments], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, check=False, timeout=timeout)
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {"error": (result.stderr.strip() or "The host helper returned no status.")[-1500:]}


def tool_status():
    result = invoke("tools")
    if result.get("error"):
        return result
    distro = host_distribution()
    bundled = bool(bundled_archive_arguments())
    tools = result.pop("tools")
    rows = []
    missing = []
    for name, path in tools.items():
        local_btrfs = name == "btrfs" and bool(shutil.which(name)) and bool(os.environ.get("FLATPAK_ID"))
        if local_btrfs or (name == "mksquashfs" and bundled):
            rows.append({"name": name, "source": "bundled"})
            continue  # one row per tool
        rows.append({"name": name, "source": "host" if path else "missing", "path": path,
                     "package": package_name(name, distro) if distro.get("family") != "unknown" and distro else ""})
        if not path:
            missing.append(name)
    return {**result, "rows": rows, "install": install_command(missing, distro)}


def _availability(tools):
    return (sorted(row["name"] for row in tools.get("rows", ()) if row.get("source") == "missing"),
            tools.get("fuseAccess"))


class SquashfsController(QObject):
    finished = Signal(str, str, "QVariantMap")
    changed = Signal(str)
    toolsFinished = Signal("QVariantMap")
    toolsChanged = Signal()

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="squashfs-library")
        self.tools_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="compression-tools")
        self.states = {}
        self.active = None
        self.tools = {}
        self.finished.connect(self._receive)
        self.toolsFinished.connect(self._receive_tools)

    @Slot(str, str, "QVariantMap")
    def _receive(self, key, path, result):
        self.active = None
        self.states[key, path] = result
        self.changed.emit(key)

    @Slot("QVariantMap")
    def _receive_tools(self, result):
        changed = _availability(result) != _availability(self.tools)
        self.tools = result
        self.toolsChanged.emit()
        if changed:
            self._forget_stale_states()

    def _forget_stale_states(self):
        """Library checks made with other tools available no longer hold."""
        selected = getattr(self.app, "_selected_game_id", "")
        for key, path in list(self.states):
            result = self.states[key, path]
            if key == selected:
                self.start(key, "status")
            elif not result.get("failed") and (result.get("state") in {None, "plain"}
                    or result.get("missing") or result.get("fuseAccess") is False):
                del self.states[key, path]

    def refresh_tools(self):
        if self.tools.get("busy"):
            return
        self.tools = {**self.tools, "busy": True}
        future = self.tools_executor.submit(tool_status)

        def finish(future):
            try:
                result = future.result()
            except Exception as error:
                result = {"error": str(error)}
            self.toolsFinished.emit(result)

        future.add_done_callback(finish)
        self.toolsChanged.emit()

    def state(self, key):
        game = self.app._find_game(key)
        if game is None:
            return {}
        if game.launcher is not Launcher.STEAM:
            return {"reason": "non-steam"}
        if uses_flatpak_steam(game):
            return {"reason": "flatpak-steam"}
        return {"eligible": True, "busy": self.active is not None,
                **self.states.get((key, str(game.install_path)), {})}

    def has_problem(self, game, engine):
        """A failed operation, an unmounted library or an unfinished transaction."""
        result = self.states.get((game.id, str(game.install_path)), {})
        if result.get("failed") or result.get("state") in {"offline", "recovery"}:
            return True
        # A probe error matters only to a game that would use SquashFS.
        return engine == "squashfs" and bool(result.get("error"))

    def start(self, key, action):
        game = self.app._find_game(key)
        if not self.state(key).get("eligible") or action not in {"status", "compress", "restore", "remount"} or self.active is not None:
            return False
        path = str(game.install_path)
        previous = self.states.get((key, path), {})
        if action != "status" and (game.update_in_progress or self.app._recompression_game_running(game)):
            self.states[key, path] = {**previous, "failed": True,
                                      "error": "Close the game and finish its Steam update before continuing."}
            self.changed.emit(key)
            return False
        self.active = key
        future = self.executor.submit(invoke, action, path)

        def finish(future):
            try:
                result = future.result()
                if missing := result.get("missing"):
                    result["install"] = install_command(missing, host_distribution())
            except Exception as error:
                result = {"error": str(error)}
            if result.get("error") and (action != "status" or previous.get("state") in {"mounted", "offline"}):
                result = {**previous, **result}
            if result.get("error") and action != "status":
                result = {**result, "failed": True}
            self.finished.emit(key, path, result)

        future.add_done_callback(finish)
        self.changed.emit(key)
        return True

    def shutdown(self):
        self.executor.shutdown(wait=True)
        self.tools_executor.shutdown(wait=True)
