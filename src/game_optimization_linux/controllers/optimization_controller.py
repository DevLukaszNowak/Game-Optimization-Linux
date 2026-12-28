from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import csv
from datetime import UTC, datetime, timedelta
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shlex
import shutil
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
import time
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QDesktopServices

from ..models import (
    Game,
    DetectedValue,
    DetectionEvidence,
    OptimizationAnalysis,
    OptimizationCandidate,
    PerformanceMeasurement,
    GameOptimizationProfile,
    Launcher,
    OptimizationOptions,
    OptimizationProfile,
)
from ..services import (
    OptiScalerError,
    ProtonTweaksError,
    SessionPerformanceData,
    aqueous,
    uses_flatpak_steam,
)
from ..models.proton_tweaks import PROTON_TWEAK_REGISTRY
from ..models.optimization_profile import (
    GAMESCOPE_DESKTOP_FIELDS,
    GAMESCOPE_PROFILE_FIELDS,
    sharpness_cli_to_percent,
    sharpness_percent_to_cli,
)
from ..services.remaster_text import current_language
from ..services.upscaling_support import supports_upscaling
from ..services.host_bootstrap import host_home_directory
from ..services.runner_integration import SteamLaunchOptionStatus
from ..services.game_capabilities import game_capabilities
from ..services.launcher_components import TOOLS as LAUNCHER_COMPONENT_TOOLS, LauncherComponentsService
from ..services.launcher_integration import launcher_argument_setting
from ..services.launcher_integration import (
    LauncherPlan,
    LauncherSyncError,
    launcher_facts,
)
from ..services.measured_optimization import manual as manual_mod
from ..services.game_optimization import SettingsConflict, measurement_mismatch, settings_bundle_verdict
from .cause_plan_controller import CausePlanController
from ..services.game_settings import (
    PREFERENCE_EFFECT, diagnosis_ids, meets_fps_target, settings_target_fps, suggested_fps_cap,
)
from ..services.performance_analysis import compare_measurements
from ..services import versehud
from ..services.tweaks_capabilities import runner_capabilities, log_directory, conflicts, merge_tweak_environment
from ..services.launcher_integration import locate_config
from ..services.game_activity import GameActivityDetector
from ..services.performance_session import RUNNER_HEARTBEAT_STALE_SECONDS, measurement_conflict
from ..services.automatic_optimization import verify_runtime_activation
from ..services.post_processing import optional_launch_environment
from ..services.frame_generation import FrameGenerationLaunch, resolve_launch as frame_generation_resolve, load_profile as load_fg_profile

if TYPE_CHECKING:
    from .app_controller import AppController

logger = logging.getLogger(__name__)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


# QML names of the desktop nested Gamescope options, e.g. gamescopeHdrItm.
_GAMESCOPE_DESKTOP_ALIASES = {_camel(name): name for name in GAMESCOPE_DESKTOP_FIELDS}


def _display_path(value: str) -> str:
    """Show the private home directory as ``~`` in previews and copied text."""

    home = str(Path.home()).rstrip("/")
    if not home or home == "/":
        return value
    return re.sub(re.escape(home) + r"(?=/|$)", "~", value)


BUNDLE_KINDS = ("settings_bundle", "launch_bundle")


def _ignored_capture(launch: Mapping[str, Any]) -> tuple[str, ...]:
    """Recording facts that a pending launch change alters on purpose."""
    upscaled = any(item.get("id") == "gamescope_fsr_upscale" for item in launch.get("items") or ())
    return ("resolution",) if upscaled else ()


class OptimizationController:
    def __init__(self, app: AppController) -> None:
        self._app = app
        self._analysis_cache_states: dict[str, str] = {}
        self._analysis_languages: dict[str, str] = {}
        self._pending_bundle_checks: set[str] = set()
        self._bundle_check_errors: dict[str, str] = {}
        # Launcher Flatpak sandbox checks run `flatpak run` (up to ~20 s) and
        # must never run on the QML thread: results are cached and refreshed
        # by one background worker.
        self._sandbox_cache: dict[tuple[str, tuple[str, ...]], tuple[float, dict[str, Any] | None, str]] = {}
        self._sandbox_jobs: dict[tuple[str, tuple[str, ...]], Future[Any]] = {}
        self._sandbox_lock = Lock()
        self._sandbox_executor: ThreadPoolExecutor | None = None
        # Heroic measurement sessions: game process observation.
        self._launcher_activity: Any | None = None
        self._launcher_negative_reads: dict[str, int] = {}
        self._launcher_next_check: dict[str, float] = {}
        self._launcher_cleanup_at = 0.0
        self._components = LauncherComponentsService(
            lambda: getattr(self._app, "_host_service", None),
            refresh_probe=self._refresh_launcher_sandbox,
        )

    _INTEGER_PROFILE_FIELDS = (
        "target_fps", "gamescope_refresh_rate", "gamescope_input_width",
        "gamescope_input_height", "gamescope_output_width", "gamescope_output_height",
        "gamescope_sharpness",
    )

    @staticmethod
    def _whole_number(value: Any, name: str) -> int:
        """Accept int, integral finite floats (QML numbers) or integer text."""
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a whole number")
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            if math.isfinite(value) and value.is_integer():
                return int(value)
            raise ValueError(f"{name} must be a whole number")
        if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
            return int(value.strip())
        raise ValueError(f"{name} must be a whole number")

    @staticmethod
    def _profile_key(game: Game | None) -> str:
        if game is None:
            return ""
        # Custom/Manual entries: a key derived from their persistent UUID.
        from ..services.measured_optimization.manual import optimization_key
        return optimization_key(game)

    def buildLaunchPreview(self, game_id: str, options: Mapping[str, Any]) -> str:
        """Build a display-only Steam launch preview."""

        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return "%command%"
        try:
            normalized_options = self._app._optimization_options(options)
            preview = self._app._provider_launch_preview(game, normalized_options)
        except Exception as error:
            self._app._report_error(f"building launch preview for {game.name}", error)
            return "%command%"

        logger.debug("Generated display-only launch preview for %s", game.id)
        return preview

    def optimizationDefaults(self, profile: str) -> dict[str, Any]:
        """Return provider-owned defaults for an optimization profile."""

        try:
            normalized_profile = self._app._coerce_enum(OptimizationProfile, profile)
            options = self._app._optimization_provider.defaults_for(normalized_profile)
        except Exception as error:
            self._app._report_error(f"loading optimization profile {profile}", error)
            return {}

        return {
            "gamemode": options.gamemode,
            "gamescope": options.gamescope,
            "fpsLimit": options.fps_limit,
            "adaptiveSync": options.adaptive_sync,
            "cursorGrab": options.cursor_grab,
            "cpuPerformanceProfile": options.cpu_performance_profile,
            "memoryMonitoring": options.memory_monitoring,
            "optiscaler": options.optiscaler,
        }

    def _proton_tweaks_to_qml(self, app_id: str) -> dict[str, Any]:
        profile = self._app._proton_tweaks_repository.load(app_id)
        gpu_vendor = str(self._app._system_info.get("gpuVendor", ""))
        return self._app._proton_tweaks_repository.to_qml(
            profile, gpu_vendor=gpu_vendor
        )

    def _tweaks_context(self, game: Game, profile) -> dict[str, Any]:
        home = host_home_directory()
        caps = runner_capabilities(game, home)
        inherited = {}
        steam_status = None
        if game.launcher in {Launcher.HEROIC, Launcher.LUTRIS}:
            try:
                config = locate_config(game, home)
                inherited = config.env(config.load())
            except (LauncherSyncError, OSError):
                pass
        elif game.launcher is Launcher.STEAM:
            steam_status = self._app._runner_integration.steam_launch_option_status(game)
            # Parse only leading environment assignments; never execute shell text.
            try:
                for part in shlex.split(steam_status.raw_launch_options):
                    key, sep, value = part.partition("=")
                    if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                        break
                    inherited[key] = value
            except ValueError:
                pass
        repository = self._app._optimization_profile_repository
        opt = repository.load(profile.app_id)
        _, scope, _ = aqueous.select_scope(opt, root=repository.root, allow_aqueous=False)
        fg = load_fg_profile(profile.app_id, self._app._proton_tweaks_repository.root)
        result = self._app._proton_tweaks_repository.to_qml(profile, gpu_vendor=str(self._app._system_info.get("gpuVendor", "")))
        directory = log_directory(game, profile.app_id, home)
        environment = profile.environment()
        if profile.states.get("proton_log") == "enabled":
            environment["PROTON_LOG_DIR"] = str(directory)
        result.update({"capabilities": caps, "activation": self._launch_activation(game, steam_status=steam_status),
                       "logDirectory": str(directory), "inheritedEnvironment": {k: v for k, v in inherited.items() if k in {d.environment_key for d in PROTON_TWEAK_REGISTRY} | {"PROTON_LOG_DIR", "DISABLE_LOW_LATENCY_LAYER"}},
                       "environment": merge_tweak_environment(inherited, environment),
                       "conflicts": conflicts(profile.states, inherited, gamescope=scope["effective"] == "gamescope", frame_generation=bool(fg.get("backend", "off") != "off")),
                       "runtimeState": "unverified",
                       "steamCommand": self._app._runner_integration.steam_command(profile.app_id) if game.launcher is Launcher.STEAM else ""})
        return result

    def getProtonTweaks(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return {"success": False, "error": "Proton Tweaks require a supported game"}
        try:
            return self._tweaks_context(game, self._app._proton_tweaks_repository.load(key))
        except (OSError, ValueError, ProtonTweaksError) as error:
            return {"success": False, "error": str(error)}

    def previewProtonTweaks(self, game_id: str, values: Mapping[str, Any]) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return {"success": False, "error": "Select a supported game"}
        try:
            repo = self._app._proton_tweaks_repository
            current = repo.load(key)
            draft = repo.from_payload(key, values)
            result = self._tweaks_context(game, draft)
            old = current.environment()
            new = draft.environment()
            result["changes"] = [{"key": k, "before": old.get(k), "after": new.get(k)} for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
            # Do not block removal of a saved legacy override after a runner update.
            result["unsupported"] = [k for k, v in draft.states.items() if v == "enabled" and current.states.get(k) != "enabled" and result["capabilities"]["support"].get(k) == "unsupported"]
            return result
        except (OSError, ValueError, ProtonTweaksError) as error:
            return {"success": False, "error": str(error)}

    def saveProtonTweaks(self, game_id: str, values: Mapping[str, Any]) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if game is None or not key:
            return {"success": False, "error": "Select a supported game"}
        try:
            preview = self.previewProtonTweaks(game_id, values)
            if not preview.get("success"):
                return preview
            if preview.get("conflicts") or preview.get("unsupported"):
                return {**preview, "success": False, "error": "Resolve the marked conflicts before applying"}
            repo = self._app._proton_tweaks_repository
            updated = repo.from_payload(key, values)
            directory = log_directory(game, key, host_home_directory())
            if updated.states.get("proton_log") == "enabled":
                directory.mkdir(parents=True, exist_ok=True)
            updated = replace(updated, extra={**updated.extra, "log_directory": str(directory)})
            repo.save(updated)
            self._app.protonTweaksChanged.emit(key)
            return self.getProtonTweaks(game_id)
        except (OSError, ValueError, ProtonTweaksError) as error:
            return {"success": False, "error": str(error)}

    def openProtonLogs(self, game_id: str) -> bool:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return False
        path = log_directory(game, key, host_home_directory())
        path.mkdir(parents=True, exist_ok=True)
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def getScopeProfile(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return {"success": False, "error": "Scope selection requires a supported game"}
        try:
            value = aqueous.load_profile(key, root=self._app._optimization_profile_repository.root)
            available = aqueous.is_available()
            return self._scope_details(game, key, value, available)
        except (OSError, ValueError) as error:
            return {"success": False, "error": str(error)}

    def saveScopeProfile(self, game_id: str, values: Mapping[str, Any]) -> dict[str, Any]:
        current = self.getScopeProfile(game_id)
        if not current.get("success"):
            return current
        game = self._app._resolve_game(game_id, show_error=False)
        try:
            aqueous.save_profile(
                self._profile_key(game), values, root=self._app._optimization_profile_repository.root
            )
            self._app._emit_toast("Scope profile saved", "success")
            return self.getScopeProfile(game_id)
        except (OSError, ValueError) as error:
            return {"success": False, "error": str(error)}

    def aqueousLastLaunch(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return {}
        return aqueous.last_history(key, root=self._app._optimization_profile_repository.root) or {}

    def _scope_details(self, game: Game | None, key: str, value: Mapping[str, Any],
                       available: bool) -> dict[str, Any]:
        runner_supported = aqueous.runner_supported()
        full_integration = (available and runner_supported and aqueous.supports_game(game)
                            and bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")))
        runtime = aqueous.selected_info()
        capabilities = aqueous.capabilities(runtime.get("version", ""))
        outer_window_controls = bool(runtime.get("patchApplied") and os.environ.get("WAYLAND_DISPLAY"))
        capabilities.update(outerFullscreen=outer_window_controls, forcedCursorCapture=outer_window_controls,
                            gameoptiVariant=runtime.get("variant", ""))
        return {**value, "success": True, "available": available, "installUrl": aqueous.INSTALL_URL,
                "fullIntegrationAvailable": full_integration, "runnerSupported": runner_supported,
                "status": "Available" if available else "Not installed",
                "vrrSupported": False, "hdrSupported": False,
                "aqueousRuntime": runtime,
                "aqueousCapabilities": capabilities,
                "hostDisplays": [display.to_dict() for display in self._app._optimization_displays()],
                "lastMeasurement": aqueous.last_history(key, root=self._app._optimization_profile_repository.root)}

    def _draft_scope(self, profile: GameOptimizationProfile, values: Mapping[str, Any]) -> dict[str, Any] | None:
        if "compositor" not in values and "aqueousOptions" not in values:
            return None
        root = self._app._optimization_profile_repository.root
        selection = aqueous.load_profile(profile.app_id, root=root)
        _, state, _ = aqueous.select_scope(profile, root=root, selection=selection, allow_aqueous=False)
        return aqueous.update_selection(selection, values.get("compositor", state["selected"]),
                                        values.get("aqueousOptions"))

    def getOptimizationProfile(self, game_id: str, include_launch_activation: bool = True) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if not app_id:
            return {"success": False, "error": "Optimization profiles require a supported game"}
        try:
            profile = self._app._optimization_profile_repository.load(app_id)
            result = self._optimization_profile_to_qml(profile, game=game)
            result["gameAnalysis"] = self.getGameOptimizationAnalysis(game_id)
            if include_launch_activation:
                result["launchActivation"] = self._launch_activation(game)
            result["launcherPreview"] = self._launcher_preview(game)
            return result
        except Exception as error:
            logger.warning("Could not load optimization profile for %s: %s", game.id, error)
            return {"success": False, "error": str(error)}

    def _launch_activation(
        self, game: Game, *, steam_status: SteamLaunchOptionStatus | None = None,
    ) -> dict[str, Any]:
        """Report whether the real launch path applies GameOpti wrappers.

        Steam games only get wrappers when Steam starts them through the
        GameOpti runner (Launch Options); local games always run through it.
        Heroic, Lutris and manual launcher entries start without the runner.
        """
        if game.launcher is Launcher.MANUAL and game.data_source.casefold() == "local":
            return {"state": "active", "message": "Local games start through the GameOpti runner"}
        if game.launcher in {Launcher.HEROIC, Launcher.LUTRIS}:
            status = self._app._launcher_integration.status(game)
            state = {"applied": "active", "unavailable": "unknown"}.get(
                str(status.get("state")), "launcher_not_applied"
            )
            return {**status, "state": state, "message": str(status.get("message", ""))}
        if game.launcher is not Launcher.STEAM:
            return {
                "state": "unsupported",
                "message": f"{game.launcher.value} launches do not use the GameOpti runner",
            }
        status = steam_status
        if status is None:
            status_method = getattr(self._app._runner_integration, "steam_launch_option_status", None)
            status = status_method(game) if callable(status_method) else None
        if status is None or status.configured is None:
            return {
                "state": "unknown",
                "message": status.message if status is not None else "Steam launch options could not be checked",
            }
        if status.configured:
            return {"state": "active", "message": "Steam starts this game through the GameOpti runner"}
        return {
            "state": "runner_not_configured",
            "message": status.message,
            "steamLaunchCommand": status.command,
        }

    @staticmethod
    def _launcher_tweaks_environment(game: Game) -> dict[str, str]:
        try:
            config = locate_config(game, host_home_directory())
            return config.env(config.load())
        except (LauncherSyncError, OSError):
            return {}

    def launcher_plan(self, game: Game, *, write: bool = False, custom_launch: Any = None,
                      profile_draft: Any = None, scope_draft: Any = None) -> LauncherPlan:
        """Wrapper prefix and environment of the saved profiles for a Heroic/Lutris game.

        Every feature (GameMode, Gamescope, OptiScaler, Proton
        tweaks) is checked on its own: one that is enabled but not available
        (on the host or inside the launcher's Flatpak) is left out of the plan
        with its reason, and the remaining features are still applied.
        """

        key = game.profile_key
        if not key:
            raise LauncherSyncError("The game has no stable profile key")
        app = self._app
        launcher = game.launcher.value
        # An unsaved optimization draft is only previewed; Apply always uses the saved profile.
        profile = profile_draft if profile_draft is not None and not write else app._optimization_profile_repository.load(key)
        profile, _, scope_warning = aqueous.select_scope(
            profile, root=app._optimization_profile_repository.root,
            selection=scope_draft if not write else None, allow_aqueous=False,
        )
        gamemode, gamescope = app._runtime_tool_detector.detect()
        if game.launcher_variant == "flatpak":
            # The wrapper runs inside the launcher's Flatpak: resolve it on
            # that sandbox's PATH (VulkanLayer extensions), never a host path.
            if gamemode.executable:
                gamemode = replace(gamemode, executable="gamemoderun")
            if gamescope.executable:
                gamescope = replace(gamescope, executable="gamescope")
        warnings: list[str] = [scope_warning] if scope_warning else []
        blockers: list[str] = []
        features: dict[str, dict[str, Any]] = {}

        def feature(name: str, enabled: bool, available: bool, reason: str = "") -> bool:
            usable = bool(enabled and available)
            features[name] = {
                "enabled": bool(enabled),
                "available": usable,
                "reason": "" if usable or not enabled else reason,
            }
            if enabled and not usable and reason:
                warnings.append(reason)
            return usable

        want_gamemode = bool(profile.gamemode_enabled)
        want_gamescope = bool(profile.gamescope_enabled and profile.gamescope_mode != "disabled")
        facts = launcher_facts(game, getattr(app._launcher_integration, "_home", None))
        builtins = dict(facts.builtins)
        builtin_labels = {"gamemode": "GameMode", "gamescope": "Gamescope"}

        def launcher_owns(name: str, wanted_tool: bool) -> bool:
            """The launcher already enables this tool: never add it twice."""
            if wanted_tool and builtins.get(name):
                feature(
                    name, True, False,
                    f"{launcher} already enables {builtin_labels[name]} for this game; "
                    "GameOpti does not add it a second time",
                )
                return True
            return False

        skip_gamemode = launcher_owns("gamemode", want_gamemode)
        skip_gamescope = launcher_owns("gamescope", want_gamescope)
        want_gamemode = want_gamemode and not skip_gamemode
        want_gamescope = want_gamescope and not skip_gamescope
        sandbox: dict[str, Any] | None = None
        pending = False
        if game.launcher_variant == "flatpak" and (want_gamemode or want_gamescope):
            wanted = [
                name
                for name, wanted_tool in (
                    ("gamemoderun", want_gamemode),
                    ("gamescope", want_gamescope),
                )
                if wanted_tool
            ]
            sandbox, sandbox_error, pending = self._launcher_sandbox(game, wanted)
            if sandbox is None:
                # Unknown (or not yet checked) sandbox: nothing may be claimed
                # to work there.
                blockers.append(sandbox_error)

        def sandbox_missing(tool: str) -> str:
            """Reason the tool is missing in the launcher's Flatpak, or ""."""
            if sandbox is None:
                return ""
            commands = set(sandbox.get("commands", ()))
            if tool == "gamemoderun":
                return "" if tool in commands else f"GameMode is not available inside the {launcher} Flatpak"
            if tool == "gamescope" and tool in commands:
                return ""
            extension = f"org.freedesktop.Platform.VulkanLayer.{self._SANDBOX_LAYER_EXTENSIONS[tool]}"
            branch = str(sandbox.get("branch", ""))
            ref = f"{extension}//{branch}" if branch else extension
            label = "Gamescope"
            return (
                f"{label} is not available inside the {launcher} Flatpak; "
                f"install it with: flatpak install flathub {ref}"
            )

        if skip_gamemode:
            use_gamemode = False
        elif want_gamemode and not gamemode.available:
            use_gamemode = feature("gamemode", True, False, gamemode.message or "GameMode is not available")
        else:
            missing = sandbox_missing("gamemoderun") if want_gamemode else ""
            use_gamemode = feature("gamemode", want_gamemode, not missing, missing)
        if skip_gamescope:
            use_gamescope = False
        elif want_gamescope and not gamescope.available:
            use_gamescope = feature("gamescope", True, False, gamescope.message or "Gamescope is not available")
        else:
            missing = sandbox_missing("gamescope") if want_gamescope else ""
            use_gamescope = feature("gamescope", want_gamescope, not missing, missing)
        plan_profile = replace(profile, gamemode_enabled=use_gamemode, gamescope_enabled=use_gamescope)

        environment: dict[str, str] = {}
        try:
            optiscaler = app._optiscaler_service.profile_repository.load(key)
            installed = optiscaler.installation_state == "installed"
            optiscaler_override = (
                optiscaler.proton_override
                if feature(
                    "optiscaler", optiscaler.enabled, installed and bool(optiscaler.proton_override),
                    "OptiScaler is enabled but not installed for this game",
                )
                else ""
            )
        except (OSError, ValueError, OptiScalerError):
            feature("optiscaler", False, False)
            optiscaler_override = ""
        try:
            proton_environment = app._proton_tweaks_repository.environment(key)
        except (OSError, ValueError, ProtonTweaksError):
            proton_environment = {}
        # Proton tweaks are PROTON_* variables: only meaningful when the
        # launcher config confirms a Proton runner for this game.
        if not feature(
            "proton", bool(proton_environment), facts.proton_runner is True,
            f"{launcher} does not report a Proton runner for this game; Proton tweaks are not applied",
        ):
            proton_environment = {}
        try:
            fg_resolved = frame_generation_resolve(key, app._optiscaler_service.profile_repository.root,
                gamescope=use_gamescope)
        except (OSError, ValueError) as error:
            blockers.append(str(error))
            fg_resolved = FrameGenerationLaunch({}, [])
        fg_environment, fg_prefix = fg_resolved.environment, fg_resolved.prefix
        # A draft is only previewed; write=True always uses the saved profile.
        custom_profile = custom_launch if custom_launch is not None and not write else self._custom_launch(key, blockers)
        plan = app._optimization_launch_planner.build(
            plan_profile, ["%command%"], gamemode=gamemode, gamescope=gamescope,
            optiscaler_override=optiscaler_override,
            post_processing_environment=self._post_environment(key),
            frame_generation_environment=fg_environment,
            frame_generation_prefix=fg_prefix,
            frame_generation_report=fg_resolved.report(),
            custom_launch=custom_profile,
            proton_environment=proton_environment,
            existing_environment=self._launcher_tweaks_environment(game),
            allow_placeholder=True,
        )
        environment.update(plan.environment)
        settings: dict[str, Any] = {}
        if (
            use_gamescope
            and game.launcher is Launcher.HEROIC
            and game.launcher_variant == "flatpak"
            and facts.proton_runner is True
        ):
            # Heroic Flatpak + UMU: pressure-vessel starts the game in a
            # Flatpak sub-sandbox with the original DISPLAY/WAYLAND_DISPLAY,
            # so the game window never reaches Gamescope's Xwayland and the
            # Gamescope WSI layer reports "Hooking has failed". Without UMU
            # Heroic runs Proton directly under Gamescope (verified: the
            # Windows process sees Gamescope's DISPLAY). Restore puts the
            # previous value back.
            settings["disableUMU"] = True
            if facts.umu_active is True:
                warnings.append(
                    "Gamescope cannot reach the game inside the UMU container of the Heroic Flatpak; "
                    "GameOpti turns on Heroic's Disable UMU option for this game while Gamescope is "
                    "used (Proton runs without the Steam Runtime container and UMU game fixes)"
                )
        from ..services.gpu_memory import load_profile as gpu_memory_profile, launch_prefix as gpu_memory_prefix
        gpu_prefix = []
        try:
            gpu_profile = gpu_memory_profile(key, app._optiscaler_service.profile_repository.root)
            if feature("gpu_memory", gpu_profile.get("priority", False) or gpu_profile.get("smartScope", False)
                       or gpu_profile.get("pressure", "default") != "default", game.launcher_variant != "flatpak",
                       "The launcher Flatpak cannot access the host systemd GPU-memory scope"):
                metrics = None
                session = app._baseline_sessions.load(key)
                if session and session.status in {"waiting_for_launcher", "recording", "waiting_for_game_exit"}:
                    metrics = session.directory / "gpu-memory.jsonl"
                gpu_prefix = gpu_memory_prefix(key, app._optiscaler_service.profile_repository.root, metrics=metrics)
        except Exception as error:  # noqa: BLE001 - protection must never stop the game
            logger.warning("GPU memory protection is not applied to %s: %s", key, error)
            warnings.append(f"GPU memory protection is not applied: {error}")
            gpu_prefix = []
        command = list(plan.command)
        marker = command.index("%command%") if "%command%" in command else len(command)
        if plan.custom_arguments:
            setting = launcher_argument_setting(game)
            if setting:
                settings[setting] = shlex.join(plan.custom_arguments)
            else:
                warnings.append(f"Custom game arguments are not supported for this {launcher} game type; they are not applied")
        hooks_prefix: list[str] = []
        if plan.pre_launch or plan.post_exit:
            from ..services import launch_hooks
            umu = False if settings.get("disableUMU") is True else facts.umu_active
            available, where, reason = launch_hooks.support(game, umu_active=umu)
            if available:
                home = Path(getattr(app._launcher_integration, "_home", None) or Path.home())
                hooks_prefix = launch_hooks.prefix(game, custom_profile, home, write=write)
                if game.launcher_variant == "flatpak":
                    warnings.append(f"Before-launch and after-exit commands run in the {where}; "
                                    "their programs must exist there")
            else:
                warnings.append(f"Before-launch and after-exit commands are not applied: {reason}")
        if "custom" in plan.wrappers and game.launcher_variant == "flatpak":
            warnings.append(f"The custom wrapper runs inside the {launcher} Flatpak sandbox; its executable must exist there")
        return LauncherPlan(
            prefix=(*hooks_prefix, *gpu_prefix, *command[:marker]),
            environment=environment,
            warnings=tuple(dict.fromkeys((*plan.warnings, *warnings))),
            blockers=tuple(blockers),
            features=features,
            included=tuple(name for name, item in features.items() if item["available"]),
            pending=pending,
            settings=settings,
        )

    _LAUNCHER_FLATPAK_IDS = {
        "Heroic": "com.heroicgameslauncher.hgl",
        "Lutris": "net.lutris.Lutris",
    }

    def _custom_launch(self, key: str, blockers: list[str] | None = None) -> Any:
        """Saved custom launch profile, or None. An unreadable file blocks launcher Apply."""
        from ..services.custom_launch import CustomLaunchError, CustomLaunchRepository
        try:
            return CustomLaunchRepository(self._app._optiscaler_service.profile_repository.root).load(key)
        except (OSError, ValueError, CustomLaunchError) as error:
            if blockers is not None:
                blockers.append(f"The custom launch profile cannot be read: {error}")
            return None

    def _post_environment(self, key: str) -> dict[str, str]:
        service = getattr(self._app, "_post_processing_service", None)
        return optional_launch_environment(key, service.root) if service is not None else {}

    def _launcher_preview(self, game: Game, profile_draft: Any = None, scope_draft: Any = None) -> dict[str, Any]:
        """Heroic/Lutris preview in the launcher's own terms; never Steam Launch Options.

        Read only: builds the plan, reads the launcher file and the GameOpti
        ownership record. ``profile_draft`` previews an unsaved optimization
        draft next to the saved plan.
        """
        if game.launcher not in {Launcher.HEROIC, Launcher.LUTRIS}:
            return {}
        app = self._app
        service = app._launcher_integration
        heroic = game.launcher is Launcher.HEROIC
        names = ({"environment": "enviromentOptions", "wrapper": "wrapperOptions", "arguments": "launcherArgs"}
                 if heroic else {"environment": "system.env", "wrapper": "system.prefix_command", "arguments": "game.args"})
        result: dict[str, Any] = {"launcher": game.launcher.value, "variant": game.launcher_variant or "native",
                                  "fields": names, "configPath": "", "current": {}, "apply": {}, "restore": {},
                                  "draft": None, "error": ""}

        def describe(plan: LauncherPlan, config: Any) -> dict[str, Any]:
            try:
                wrapper = config.wrapper_for(plan.prefix) if plan.prefix and config is not None else None
            except LauncherSyncError as error:
                wrapper = {"text": shlex.join(plan.prefix), "error": str(error)}
            return {"environment": {k: str(v) for k, v in sorted(plan.environment.items())},
                    "wrapper": wrapper, "settings": {k: v for k, v in sorted(plan.settings.items())},
                    "warnings": list(plan.warnings), "blockers": list(plan.blockers), "pending": bool(plan.pending),
                    "revision": plan.digest(), "empty": plan.empty, "included": list(plan.included),
                    "skipped": {name: item.get("reason", "") for name, item in plan.features.items()
                                if item.get("enabled") and not item.get("available")}}
        try:
            saved_plan = self.launcher_plan(game)
        except (LauncherSyncError, OSError, ValueError) as error:
            return {**result, "error": str(error)}
        config = None
        try:
            config = locate_config(game, getattr(service, "_home", None))
            document = config.load()
            settings = {}
            for key in ("disableUMU", "launcherArgs") if heroic else ("args",):
                try:
                    value = config.setting(document, key)
                except LauncherSyncError:
                    continue
                settings[key] = None if value == "__gameopti_missing__" else value
            result["configPath"] = str(config.path)
            result["current"] = {"environment": config.env(document), "wrapper": config.wrapper_text(document),
                                 "settings": settings, "builtins": dict(config.builtin_features(document))}
        except (LauncherSyncError, OSError, ValueError) as error:
            result["error"] = str(error)
        result["apply"] = describe(saved_plan, config)
        record = service._load_record(game) if hasattr(service, "_load_record") else None
        if record:
            result["restore"] = {"environment": {k: v.get("previous") for k, v in sorted(record.get("env", {}).items())},
                                 "dll": {k: v.get("previous") for k, v in sorted(record.get("dll", {}).items())},
                                 "settings": {k: (None if v.get("previous") == "__gameopti_missing__" else v.get("previous"))
                                              for k, v in sorted(record.get("settings", {}).items())},
                                 "wrapper": record.get("wrapper"), "appliedAt": record.get("appliedAt", ""),
                                 "appliedRevision": record.get("planDigest", ""),
                                 "byteIdentical": bool(record.get("appliedDigest")) and bool(config)
                                 and hashlib.sha256(config.text.encode()).hexdigest() == record.get("appliedDigest")}
        key = game.profile_key
        stamps = {}
        for name, repository in (("optimization", app._optimization_profile_repository),
                                 ("protonTweaks", app._proton_tweaks_repository)):
            try:
                path = repository.path(key)
                stamps[name] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat() if path.is_file() else ""
            except (OSError, ValueError, AttributeError):
                stamps[name] = ""
        result["savedAt"] = stamps
        result["state"] = ("not_applied" if not record else
                           "applied" if record.get("planDigest") == saved_plan.digest() else "outdated")
        if profile_draft is not None:
            try:
                draft_plan = self.launcher_plan(game, profile_draft=profile_draft, scope_draft=scope_draft)
                draft = describe(draft_plan, config)
                result["draft"] = draft if draft["revision"] != result["apply"]["revision"] else None
            except (LauncherSyncError, OSError, ValueError) as error:
                result["draft"] = {"error": str(error)}
        return result

    def _plan_source(self, app_id: str, plan: Any, draft: bool, game: Game | None) -> dict[str, Any]:
        """Describe the profile sources used by the launch preview."""
        from ..services.frame_generation import profile_path as fg_profile_path
        root = self._app._optiscaler_service.profile_repository.root
        path = fg_profile_path(app_id, root) if app_id else None
        saved, configured, modified = "", "", ""
        try:
            if path is not None and path.is_file():
                state = load_fg_profile(app_id, root)
                saved, configured = str(state.get("backend", "")), str(state.get("configuredAt", ""))
                modified = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        except (OSError, ValueError):
            saved = "invalid"
        post = {}
        try:
            from ..services.post_processing import load_profile as load_post_profile
            post = load_post_profile(app_id, root)
        except (OSError, ValueError):
            pass
        commit = ""
        try:
            info = Path("/.flatpak-info").read_text(encoding="utf-8")
            commit = next((line.split("=", 1)[1].strip() for line in info.splitlines() if line.startswith("app-commit=")), "")
        except OSError:
            pass
        digest = hashlib.sha256(json.dumps(plan.to_dict(), sort_keys=True, default=str).encode()).hexdigest()
        if game is not None and game.launcher in {Launcher.HEROIC, Launcher.LUTRIS}:
            runner_source = f"{game.launcher.value} launch integration"
        elif game is not None and game.launcher is Launcher.MANUAL:
            runner_source = "GameOpti local game launcher"
        elif os.environ.get("FLATPAK_ID"):
            runner_source = "Installed Flatpak at launch time (flatpak run --command=game-optimization-run)"
        else:
            runner_source = "GameOpti Steam runner"
        return {"source": "optimization_draft" if draft else "saved_profiles", "savedFrameGenerationBackend": saved,
                "frameGenerationConfiguredAt": configured, "frameGenerationProfileModifiedAt": modified,
                "postProcessingBackend": str(post.get("backend", "off")) if post.get("phase") == "installed" else "off",
                "planRevision": digest[:12], "generatedAt": datetime.now(UTC).isoformat(),
                "applicationCommit": commit[:12],
                "runnerSource": runner_source}
    _SANDBOX_LAYER_EXTENSIONS = {"gamescope": "gamescope"}

    _SANDBOX_TOOLS = ("gamemoderun", "gamescope")
    _SANDBOX_TTL_SECONDS = 60.0
    _SANDBOX_FAILURE_TTL_SECONDS = 10.0

    def _launcher_sandbox(
        self, game: Game, wanted: list[str]
    ) -> tuple[dict[str, Any] | None, str, bool]:
        """Commands and Vulkan layer extensions inside the launcher's Flatpak.

        Never blocks the caller: the host check (``flatpak run``, up to ~20 s)
        runs on a background worker and its result is cached.  Returns
        (capabilities | None, reason, pending).  ``None`` means unknown or not
        checked yet; that blocks Apply instead of pretending the tools exist.
        """

        launcher = game.launcher.value
        app_id = self._LAUNCHER_FLATPAK_IDS.get(launcher, "")
        host = getattr(self._app, "_host_service", None)
        if not app_id or host is None:
            return None, f"{launcher} Flatpak cannot be checked from here", False
        # Always the full tool set: one cached answer serves the launch plan and
        # the capabilities of every game of this launcher.
        del wanted
        key = (app_id, self._SANDBOX_TOOLS)
        now = time.monotonic()
        with self._sandbox_lock:
            cached = self._sandbox_cache.get(key)
            if cached is not None:
                checked_at, capabilities, reason = cached
                ttl = self._SANDBOX_TTL_SECONDS if capabilities is not None else self._SANDBOX_FAILURE_TTL_SECONDS
                if now - checked_at < ttl:
                    return capabilities, reason, False
            job = self._sandbox_jobs.get(key)
            if job is None or job.done():
                if self._sandbox_executor is None:
                    self._sandbox_executor = ThreadPoolExecutor(
                        max_workers=1, thread_name_prefix="game-optimization-launcher-sandbox"
                    )
                self._sandbox_jobs[key] = self._sandbox_executor.submit(
                    self._probe_launcher_sandbox, host, launcher, app_id, key
                )
        if cached is not None:
            # Serve the stale answer while it refreshes in the background.
            return cached[1], cached[2], False
        return None, f"Checking the {launcher} Flatpak sandbox; try again in a moment", True

    def _probe_launcher_sandbox(
        self, host: Any, launcher: str, app_id: str, key: tuple[str, tuple[str, ...]]
    ) -> None:
        try:
            capabilities = host.flatpak_app_capabilities(app_id, list(key[1]))
            runtime = host.flatpak_runtime(app_id) if capabilities is not None else ""
        except Exception as error:  # noqa: BLE001 - shown as a blocker
            result: tuple[dict[str, Any] | None, str] = (
                None, f"The {launcher} Flatpak sandbox could not be checked: {error}",
            )
        else:
            if capabilities is None:
                result = (None, f"The {launcher} Flatpak sandbox could not be checked")
            else:
                branch = runtime.rsplit("/", 1)[-1] if runtime else ""
                result = ({**capabilities, "branch": branch}, "")
        with self._sandbox_lock:
            self._sandbox_cache[key] = (time.monotonic(), *result)

    def _refresh_launcher_sandbox(self, app_id: str) -> dict[str, Any] | None:
        """Drop every cached sandbox answer of ``app_id`` and probe again now.
        Blocking: only called from the components worker."""
        host = getattr(self._app, "_host_service", None)
        if host is None:
            return None
        invalidate = getattr(host, "invalidate_app_capabilities", None)
        if callable(invalidate):
            invalidate(app_id)
        key = (app_id, self._SANDBOX_TOOLS)
        with self._sandbox_lock:
            self._sandbox_cache.pop(key, None)
        launcher = next(
            (name for name, value in self._LAUNCHER_FLATPAK_IDS.items() if value == app_id), app_id
        )
        self._probe_launcher_sandbox(host, launcher, app_id, key)
        with self._sandbox_lock:
            cached = self._sandbox_cache.get(key)
        return cached[1] if cached is not None else None

    def _components_needed(self, game: Game) -> tuple[str, list[str], bool]:
        """(launcher app id, tools the profile needs but the launcher sandbox
        lacks, sandbox still pending)."""
        app_id = self._LAUNCHER_FLATPAK_IDS.get(game.launcher.value, "")
        if game.launcher_variant != "flatpak" or not app_id or not game.profile_key:
            return "", [], False
        repository = self._app._optimization_profile_repository
        profile = repository.load(game.profile_key)
        _, scope, _ = aqueous.select_scope(profile, root=repository.root, allow_aqueous=False)
        wanted = {
            "gamescope": scope["effective"] == "gamescope",
        }
        environments = self._launcher_tool_environments(game)
        pending = any(item.get("pending") for item in environments.values())
        needed = [
            tool for tool in LAUNCHER_COMPONENT_TOOLS
            if wanted.get(tool) and environments.get(tool, {}).get("launcher") is False
        ]
        return app_id, needed, pending

    def getLauncherComponents(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"components": [], "future": [], "pending": False, "canRepair": False}
        app_id, needed, pending = self._components_needed(game)
        if not app_id:
            return {"components": [], "future": [], "pending": False, "canRepair": False}
        status = self._components.status(app_id, needed, launcher_label=game.launcher.value)
        status["pending"] = bool(status.get("pending") or pending)
        # Installed (available in the sandbox), applied to the launcher and
        # active in a game are separate facts; activity is never claimed
        # without runtime evidence.
        launcher_status: dict[str, Any] = {}
        if status.get("components"):
            try:
                launcher_status = self._app._launcher_integration.status(game)
            except Exception:  # noqa: BLE001 - informational only
                launcher_status = {}
        included = set(launcher_status.get("included", ()))
        applied = launcher_status.get("state") == "applied"
        for item in status.get("components", ()):
            item["applied"] = bool(applied and item.get("tool") in included)
            item["runtimeVerified"] = False
        return status

    def repairLauncherComponents(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"success": False, "error": "Select a game first"}
        app_id, needed, _pending = self._components_needed(game)
        started = self._components.repair(
            app_id, needed,
            launcher_running=lambda: self._app._launcher_integration.launcher_running(game),
        ) if app_id else []
        result = self.getLauncherComponents(game_id)
        result["success"] = bool(started)
        result["started"] = started
        if not started:
            result["error"] = "Nothing can be installed right now"
        return result

    def shutdown(self) -> None:
        self._components.shutdown()
        executor = self._sandbox_executor
        self._sandbox_executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def getGameCapabilities(self, game_id: str) -> dict[str, Any]:
        """Cheap per-game feature availability with concrete reasons."""
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {}
        service = self._app._launcher_integration
        facts = writable = None
        tools = None
        if service.supports(game):
            facts = launcher_facts(game, getattr(service, "_home", None))
            writable = service.config_access(game) if facts.config_found else None
            tools = self._launcher_tool_environments(game)
        result = game_capabilities(
            game, launcher_facts=facts, launcher_writable=writable, launcher_tools=tools
        )
        from ..services.measured_optimization.manual import is_manual
        if is_manual(game):
            # Custom games: the optimization profile and measured workflow are
            # available exactly when the launch path can be measured.
            from ..services.measured_optimization.capabilities import REASONS
            support = self.manual_measurement_support(game)
            reason = support.get("reason") or REASONS.get(support.get("code", ""), "")
            result["optimization"] = {"available": bool(support["supported"]),
                                      "reason": "" if support["supported"] else reason}
        return result

    _TOOL_LABELS = {"gamemoderun": "GameMode", "gamescope": "Gamescope"}

    def _cached_host_tools(self) -> dict[str, bool | None]:
        """Host availability only from detectors that already ran (never
        blocks the GUI thread with a host call)."""
        result: dict[str, bool | None] = {name: None for name in self._TOOL_LABELS}
        cached = getattr(self._app._runtime_tool_detector, "_cache", None)
        if isinstance(cached, tuple) and len(cached) == 2:
            result["gamemoderun"] = bool(cached[0].available)
            result["gamescope"] = bool(cached[1].available)
        return result

    def _launcher_tool_environments(self, game: Game) -> dict[str, dict[str, Any]]:
        """GameMode/Gamescope per environment: host, GameOpti's own
        sandbox and the launcher/game runtime that really starts the game."""
        launcher = game.launcher.value
        host = self._cached_host_tools()
        sandbox: dict[str, Any] | None = None
        reason = ""
        pending = False
        flatpak = game.launcher_variant == "flatpak"
        if flatpak:
            sandbox, reason, pending = self._launcher_sandbox(game, list(self._SANDBOX_TOOLS))
        commands = set((sandbox or {}).get("commands", ()))
        branch = str((sandbox or {}).get("branch", ""))
        result: dict[str, dict[str, Any]] = {}
        for tool, label in self._TOOL_LABELS.items():
            if flatpak:
                if sandbox is None:
                    in_launcher: bool | None = None
                else:
                    in_launcher = tool in commands
            else:
                in_launcher = host[tool]
            if in_launcher is True:
                entry_reason = ""
            elif in_launcher is False:
                entry_reason = (
                    f"{label} is not available in the {launcher} Flatpak environment"
                    f" (runtime {branch or 'unknown'})"
                    if flatpak else f"{label} is not installed on the host"
                )
            else:
                entry_reason = reason or f"{label} availability for {launcher} is not known yet"
            result[tool] = {
                "label": label,
                "host": host[tool],
                "gameopti": bool(shutil.which(tool)),
                "launcher": in_launcher,
                "launcherEnvironment": (
                    f"{launcher} Flatpak (runtime {branch})" if flatpak and branch
                    else f"{launcher} Flatpak" if flatpak else "host"
                ),
                "available": in_launcher is True,
                "pending": bool(pending),
                "reason": entry_reason,
            }
        return result

    def getLauncherIntegration(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"state": "unsupported", "message": "Select a game first"}
        return self._app._launcher_integration.status(game)

    def _launcher_change(self, game_id: str, action: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"state": "unsupported", "message": "Select a game first", "success": False}
        service = self._app._launcher_integration
        try:
            result = getattr(service, action)(game)
        except (LauncherSyncError, OSError) as error:
            logger.warning("Launcher %s failed for %s: %s", action, game.id, error)
            return {**service.status(game),
                    "success": False, "error": str(error)}
        try:
            from ..services import launch_hooks
            home = Path(getattr(service, "_home", None) or Path.home())
            record = service._load_record(game) if action == "apply" else None
            text = " ".join(str(v) for v in ((record or {}).get("wrapper") or {}).values())
            directory = launch_hooks.location(game, home)
            keep = [path for path in directory.iterdir() if str(path) in text] if text and directory.is_dir() else []
            launch_hooks.prune(game, home, keep)
        except (OSError, ValueError) as error:
            logger.warning("Could not tidy GameOpti launch hook files for %s: %s", game.id, error)
        return {**result, "success": True}

    def applyLauncherIntegration(self, game_id: str) -> dict[str, Any]:
        return self._launcher_change(game_id, "apply")

    def restoreLauncherIntegration(self, game_id: str) -> dict[str, Any]:
        return self._launcher_change(game_id, "restore")

    def previewOptimizationProfile(
        self, game_id: str, values: Mapping[str, Any]
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if not app_id:
            return {"success": False, "error": "Optimization profiles require a supported game"}
        try:
            profile = self._app._optimization_profile_from_payload(app_id, values)
            scope = self._draft_scope(profile, values)
            result = self._optimization_profile_to_qml(profile, game=game, scope_draft=scope, draft=True)
            result["launchActivation"] = self._launch_activation(game)
            result["launcherPreview"] = self._launcher_preview(game, profile, scope)
            return result
        except Exception as error:
            return {"success": False, "error": str(error)}

    def saveOptimizationProfile(
        self, game_id: str, values: Mapping[str, Any]
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if not app_id:
            return {"success": False, "error": "Optimization profiles require a supported game"}
        try:
            repository = self._app._optimization_profile_repository
            profile = self._app._optimization_profile_from_payload(app_id, values)
            scope = self._draft_scope(profile, values)
            display = self._app._optimization_display_for(profile.target_display_id)
            recommendation = self._app._optimization_advisor.recommend(
                profile,
                display,
                self._saved_session_performance(app_id),
                system_info=self._app._system_info,
            )
            profile = replace(
                profile,
                target_fps=(
                    recommendation.target_fps
                    if profile.preset == "custom" and profile.target_fps_mode == "automatic"
                    else profile.target_fps
                ),
                last_recommendation=recommendation.to_dict(),
                updated_at=datetime.now(UTC),
            )
            gamemode, _gamescope = self._app._runtime_tool_detector.detect()
            if profile.gamemode_enabled and not gamemode.available:
                raise ValueError(gamemode.message)
            result = self._optimization_profile_to_qml(profile, game=game, scope_draft=scope)
            with aqueous.profile_update(app_id, scope, root=repository.root):
                path = repository.save(profile)
            result.update({"success": True, "profilePath": str(path),
                           "launchActivation": self._launch_activation(game),
                           "launcherPreview": self._launcher_preview(game)})
            self._app._emit_toast("Optimization profile saved", "success")
            return result
        except Exception as error:
            self._app._emit_toast(f"Could not save optimization profile: {error}", "error")
            return {"success": False, "error": str(error)}

    def _gamescope_hdr_readiness(self, gamescope: Any) -> dict[str, Any]:
        """Evidence-based HDR hints; the monitor's HDR support is never claimed."""

        session = str(os.environ.get("XDG_SESSION_TYPE", "")).strip().casefold()
        wayland = session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
        supported = "--hdr-enabled" in set(gamescope.effective_options)
        vendor = str(self._app._system_info.get("gpuVendor", "")).casefold()
        wsi = str(gamescope.to_dict().get("wsiEnvironment") or "")
        notes = ["wayland_session" if wayland else "not_wayland_session"]
        if not supported:
            notes.append("hdr_flag_missing")
        if "nvidia" in vendor:
            notes.append("nvidia_modeset")
        if wsi:
            notes.append("wsi_detected")
        elif os.environ.get("FLATPAK_ID"):
            notes.append("wsi_checked_at_launch")
        else:
            notes.append("wsi_missing")
        state = "unavailable" if not supported else "ready" if wayland else "warning"
        return {"state": state, "notes": notes, "wsiEnvironment": wsi, "session": session}

    def refreshGamescopeDetection(self) -> dict[str, Any]:
        """Re-run ``gamescope --version`` / ``--help`` once, on user request."""

        _gamemode, gamescope = self._app._runtime_tool_detector.detect(refresh=True)
        result = gamescope.to_dict()
        result["hdrReadiness"] = self._gamescope_hdr_readiness(gamescope)
        return result

    def resetGamescopeSettings(self, game_id: str) -> dict[str, Any]:
        """Restore only this game's Gamescope fields to the program defaults."""

        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if game is None or not app_id:
            return {"success": False, "error": "Optimization profiles require a supported game"}
        try:
            repository = self._app._optimization_profile_repository
            previous = repository.load(app_id)
            defaults = type(previous).default(app_id)
            settings = {name: getattr(defaults, name) for name in GAMESCOPE_PROFILE_FIELDS}
            if aqueous.load_profile(app_id, root=repository.root)["scope"] == "gamescope":
                settings.update(gamescope_enabled=True, gamescope_mode="native")
            profile = replace(
                previous,
                **settings,
                updated_at=datetime.now(UTC),
            )
            path = repository.save(profile)
        except Exception as error:
            self._app._emit_toast(f"Could not restore Gamescope settings: {error}", "error")
            return {"success": False, "error": str(error)}
        result = self._optimization_profile_to_qml(profile, game=game)
        result.update({"success": True, "profilePath": str(path),
                       "launchActivation": self._launch_activation(game),
                       "launcherPreview": self._launcher_preview(game)})
        self._app._emit_toast("Gamescope settings restored", "success")
        return result

    def startGamescopeTest(
        self, game_id: str, values: Mapping[str, Any], include_hdr: bool = False
    ) -> dict[str, Any]:
        """Run ``gamescope [current args] -- vkcube``; nothing is saved.

        HDR is dropped unless the user explicitly confirmed an HDR test.
        """

        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if game is None or not app_id:
            return {"success": False, "code": "unsupported_game",
                    "message": "Optimization profiles require a supported game"}
        try:
            profile = self._app._optimization_profile_from_payload(app_id, values)
        except Exception as error:
            return {"success": False, "code": "invalid", "message": str(error)}
        _gamemode, gamescope = self._app._runtime_tool_detector.detect()
        if not gamescope.available:
            return {"success": False, "code": "gamescope_missing",
                    "message": gamescope.message or "Gamescope is not installed"}
        profile = replace(
            profile,
            gamescope_enabled=True,
            gamescope_mode=profile.gamescope_mode if profile.gamescope_mode != "disabled" else "custom",
            gamemode_enabled=False,
            gamescope_hdr=bool(profile.gamescope_hdr and include_hdr),
        )
        try:
            plan = self._app._optimization_launch_planner.build(
                profile, ["vkcube"], gamemode=_gamemode, gamescope=gamescope,
            )
        except Exception as error:
            return {"success": False, "code": "invalid", "message": str(error)}
        allowed = gamescope.wsi_environment[:1] if gamescope.wsi_environment else ()
        environment = {key: value for key, value in plan.environment.items() if key in allowed}
        result = self._app._gamescope_test_run.start(
            gamescope.executable, list(plan.gamescope_wrapper[1:-1]), environment
        ).to_dict()
        result["running"] = self._app._gamescope_test_run.running
        result["arguments"] = [_display_path(value) for value in plan.gamescope_wrapper[1:-1]]
        return result

    def stopGamescopeTest(self) -> bool:
        return self._app._gamescope_test_run.stop()

    def testGameOptimizationRunner(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if not app_id:
            return {"success": False, "message": "Optimization profiles require a supported game"}
        result = self._app._runner_integration.test(app_id)
        self._app._emit_toast(
            str(result.get("message", "Runner test completed")),
            "success" if result.get("success") else "warning",
        )
        return result

    def analyzeGameOptimization(
        self, game_id: str, log_path: str = ""
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if game is None or not app_id:
            return {"success": False, "error": "Game analysis requires an available game"}
        if game_id in self._app._optimization_jobs:
            return {"success": True, "status": "running", "gameId": game_id}
        try:
            profile = self._app._optimization_profile_repository.load(app_id)
            display = self._app._optimization_display_for(profile.target_display_id)
            gamemode, gamescope = self._app._runtime_tool_detector.detect()
            selected_log = Path(log_path).expanduser().resolve(strict=True) if log_path else None
            future = self._app._optimization_executor.submit(
                self._analyze_game,
                game,
                profile,
                display,
                dict(self._app._system_info),
                selected_log,
                gamemode.available,
                gamescope.available,
            )
            self._app._optimization_jobs[game_id] = future
        except Exception as error:
            return {"success": False, "error": str(error) or type(error).__name__}
        return {
            "success": True,
            "status": "running",
            "gameId": game_id,
            "baselineLog": str(selected_log or ""),
        }

    def request_frametime(self, game_id: str, request_id: str, before: str, after: str) -> bool:
        game = self._app._resolve_game(game_id, show_error=False)
        key = self._profile_key(game)
        if not key:
            return False

        def load() -> dict[str, Any]:
            repo = self._app._baseline_sessions
            output = self._launcher_measurement_root(game) if game.launcher is Launcher.HEROIC else None
            logs = repo.saved_logs(key, output)
            if not before and not after:
                sessions = []
                for identifier, path in logs.items():
                    try:
                        date = datetime.strptime(identifier.split("-", 1)[0], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                        written_at = path.stat().st_mtime_ns
                    except (OSError, ValueError):
                        continue
                    sessions.append({
                        "id": identifier, "recordedAt": date.isoformat(),
                        "filename": repo.saved_log_name(path), "writtenAt": written_at,
                    })
                sessions.sort(key=lambda row: (row["recordedAt"], row["writtenAt"]), reverse=True)
                for row in sessions:
                    del row["writtenAt"]
                return {"sessions": sessions}
            if before == after or before not in logs or after not in logs:
                return {"error": "Select two available sessions."}
            if logs[before].suffix != logs[after].suffix:
                return {"error": "Record both sessions with the same recorder."}
            traces = []
            for identifier in (before, after):
                path = logs[identifier]
                traces.append(self._app._mangohud_log_parser.frametime_trace(path))
            return {"traces": traces}

        def complete(future: Future) -> None:
            try:
                result = future.result()
            except (OSError, ValueError, csv.Error):
                result = {"error": "Could not read the recording."}
            self._app.frametimeHistoryReady.emit(game_id, request_id, result)

        try:
            self._app._optimization_executor.submit(load).add_done_callback(complete)
        except RuntimeError:
            return False
        return True

    def recordOptimizationBaseline(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        logger.info(
            "Optimization measurement requested: kind=baseline gameId=%s appId=%s",
            game_id,
            app_id or "unresolved",
        )
        active_change = self._active_optimization_change(game)
        if active_change is not None:
            if active_change.get("kind") == "runtime_profile":
                return self._measurement_rejection(
                    game_id,
                    app_id,
                    "baseline",
                    "pending_automatic_comparison",
                    "Record a comparison or revert the pending Automatic Optimization test first",
                )
            return self._measurement_rejection(
                game_id,
                app_id,
                "baseline",
                "pending_settings_comparison",
                "Record a comparison or revert the pending setting test first",
            )
        return self._record_optimization_measurement(game_id, kind="baseline")

    LAUNCHER_MEASUREMENT_UNSUPPORTED = (
        "Automatic recording is not available for Lutris games yet. Record the "
        "game in the VerseHUD application and use Import recording"
    )
    # Heroic Flatpak may write only below ~/Games/Heroic (permission
    # ~/Games/Heroic:create); VerseHUD records from inside the game there.
    HEROIC_MEASUREMENT_FOLDER = "Games/Heroic/.gameopti-measurements"
    LAUNCHER_EXIT_CONFIRMATIONS = 3
    LAUNCHER_PROCESS_CHECK_SECONDS = 5.0
    MANUAL_PROCESS_CHECK_SECONDS = 2.0

    def _launcher_measurement_root(self, game: Game) -> Path | None:
        if game.launcher_variant != "flatpak":
            return None  # a native launcher can use GameOpti's own folder
        return host_home_directory(os.environ) / self.HEROIC_MEASUREMENT_FOLDER

    def _process_detector(self) -> Any | None:
        """Read-only game process check (host ``ps`` inside Flatpak)."""
        if self._launcher_activity is not None:
            return self._launcher_activity
        host = getattr(self._app, "_host_service", None)
        host_processes = (
            host.host_process_commands
            if host is not None and getattr(host, "in_flatpak", False)
            else None
        )
        detector = GameActivityDetector(
            lambda game_id: self._app._resolve_game(game_id, show_error=False),
            host_processes=host_processes,
        )
        if not detector.can_observe_processes:
            return None
        self._launcher_activity = detector
        return detector

    def _record_launcher_measurement(self, game: Game, app_id: str, kind: str) -> dict[str, Any]:
        """Install the one-shot Heroic wrapper and observe the game process."""
        service = self._app._launcher_integration
        launcher = game.launcher.value
        game_id = game.id
        if self._process_detector() is None:
            return self._measurement_rejection(
                game_id, app_id, kind, "process_list_unavailable",
                "GameOpti cannot see running games here, so it could not tell when the game ends",
            )
        if service.launcher_running(game) is True:
            return self._measurement_rejection(
                game_id, app_id, kind, "launcher_running",
                f"Close {launcher} first; GameOpti starts it for the measurement",
            )
        session = None
        try:
            session = self._app._baseline_sessions.create(
                app_id, game_id, kind=kind, launcher=launcher,
                output_root=self._launcher_measurement_root(game),
            )
            environment = self._app._baseline_sessions.environment(session)
            if environment:
                service.begin_measurement(game, environment)
            else:
                self._app._emit_toast(versehud.UNAVAILABLE, "warning")
            if kind == "baseline":
                self._app._optimization_comparisons.pop(game_id, None)
            command = self._app._launcher_native.launch(game)
            session = self._app._baseline_sessions.mark_launcher_started(
                app_id, session.id, shlex.join(str(part) for part in command)
            ) or session
        except Exception as error:  # noqa: BLE001 - reported to the user
            if session is not None:
                try:
                    self._app._baseline_sessions.fail(app_id, str(error), session.id)
                except Exception:  # noqa: BLE001
                    pass
            try:
                service.end_measurement(game)
            except Exception:  # noqa: BLE001 - retried by the poller
                pass
            return self._measurement_rejection(
                game_id, app_id, kind, "session_start_failed", str(error) or type(error).__name__,
            )
        self._launcher_negative_reads.pop(game_id, None)
        self._launcher_next_check.pop(game_id, None)
        self._app._active_baseline_games.add(game_id)
        self._app._baseline_statuses[game_id] = session.status
        self._app.optimizationAnalysisChanged.emit(game_id)
        self._app._emit_toast(
            f"{launcher} is starting the game; recording starts with the game", "info",
        )
        logger.info(
            "Optimization measurement session started: kind=%s gameId=%s appId=%s "
            "sessionId=%s status=%s launcher=%s config=%s",
            kind, game_id, app_id, session.id, session.status, launcher, session.config_path,
        )
        return {"success": True, "status": session.status, "baselineSession": session.to_dict()}

    def _poll_launcher_session(self, game: Game, app_id: str, session: Any) -> Any:
        """Advance a Heroic measurement session from the observed game process."""
        sessions = self._app._baseline_sessions
        now = time.monotonic()
        if now < self._launcher_next_check.get(game.id, 0.0):
            return session
        manual = session.launcher == "Manual"
        self._launcher_next_check[game.id] = now + (self.MANUAL_PROCESS_CHECK_SECONDS if manual
                                                    else self.LAUNCHER_PROCESS_CHECK_SECONDS)
        detector = self._process_detector()
        if manual:
            if detector is not None:
                detector.invalidate()  # a short game must not be missed behind the shared cache
            running, match = self._manual_game_running(game)
        else:
            running = detector.game_process_running(game.id) if detector is not None else None
            match = getattr(detector, "last_match", {}).get(game.id, "") if detector is not None else ""
        if session.status == "waiting_for_launcher" and versehud.has_state(session.log_directory, "ended"):
            sessions.mark_launcher_game_running(app_id, session.id, "")
            return sessions.finish_launcher_session(app_id, session.id) or session
        if running is True:
            self._launcher_negative_reads.pop(game.id, None)
            return sessions.mark_launcher_game_running(app_id, session.id, match) or session
        if session.status == "waiting_for_launcher":
            if datetime.now(UTC) - session.created_at > timedelta(seconds=session.handshake_timeout_seconds):
                return sessions.fail(
                    app_id,
                    f"The game did not start within {session.handshake_timeout_seconds} seconds "
                    f"after {session.launcher} was opened",
                    session.id,
                ) or session
            return session
        if running is False:
            count = self._launcher_negative_reads.get(game.id, 0) + 1
            self._launcher_negative_reads[game.id] = count
            if count >= self.LAUNCHER_EXIT_CONFIRMATIONS:
                self._launcher_negative_reads.pop(game.id, None)
                return sessions.finish_launcher_session(app_id, session.id) or session
        elif session.started_at and datetime.now(UTC) - session.started_at > timedelta(hours=4, minutes=5):
            return sessions.fail(
                app_id, "Recording exceeded four hours.", session.id,
            ) or session
        return session

    def manual_measurement_support(self, game: Game) -> dict[str, Any]:
        """Whether this Custom/Manual entry can be measured, with the exact reason."""
        from ..services.measured_optimization import manual
        getter = getattr(self._app._game_provider, "manual_config", None)
        configuration = getter(game.id) if callable(getter) else None
        if configuration is None:
            return {"supported": False, "code": "manual_config_missing", "runner": {}}
        if not manual.optimization_key(game):
            return {"supported": False, "code": "manual_identity_invalid", "runner": {}}
        runner = manual.runner_info(configuration)
        if runner["code"]:
            return {"supported": False, "code": runner["code"], "runner": runner, "configuration": configuration}
        if not manual.tree_tracking_available():
            return {"supported": False, "code": "manual_tree_unverified", "runner": runner, "configuration": configuration}
        if not game.launch_available:
            return {"supported": False, "code": "manual_unavailable", "runner": runner, "configuration": configuration,
                    "reason": game.launch_unavailable_reason}
        return {"supported": True, "code": "", "runner": runner, "configuration": configuration}

    def _manual_game_running(self, game: Game) -> tuple[bool | None, str]:
        from ..services.measured_optimization.manual import ManualProcessMatcher
        support = self.manual_measurement_support(game)
        detector = self._process_detector()
        if detector is None or "configuration" not in support:
            return None, ""
        matcher = ManualProcessMatcher(support["configuration"], support["runner"].get("kind", ""))
        commands = detector.process_commands()
        if commands is None:
            return None, ""
        match = next((line for line in commands if matcher.matches(line)), "")
        return bool(match), match

    def _record_manual_measurement(self, game: Game, app_id: str, kind: str) -> dict[str, Any]:
        """Baseline/comparison for a Custom/Manual game through its own launch path.

        The launch is the normal Manual lifecycle (same runner, environment,
        custom launch and pre/post commands) inside a tracked host scope; only
        the game command gets private recording settings.
        """
        from ..services.measured_optimization.capabilities import REASONS
        game_id = game.id
        support = self.manual_measurement_support(game)
        if not support["supported"]:
            return self._measurement_rejection(game_id, app_id, kind, support["code"],
                                               support.get("reason") or REASONS.get(support["code"], support["code"]))
        if self._process_detector() is None:
            return self._measurement_rejection(
                game_id, app_id, kind, "process_list_unavailable",
                "GameOpti cannot see running games here, so it could not tell when the game ends")
        if game.id in getattr(self._app, "_manual_launch_jobs", {}) or self._manual_game_running(game)[0]:
            reason = (
                "Finish the game session first, then launch the comparison."
                if kind == "comparison" else "The game is running"
            )
            return self._measurement_rejection(game_id, app_id, kind, "game_running", reason)
        session = None
        try:
            session = self._app._baseline_sessions.create(
                app_id, game_id, kind=kind, launcher="Manual",
            )
            if kind == "baseline":
                self._app._optimization_comparisons.pop(game_id, None)
            environment = self._app._baseline_sessions.environment(session)
            if not environment:
                self._app._emit_toast(versehud.UNAVAILABLE, "warning")
            plan = self._app._manual_launch_plan(
                game, support["configuration"],
                measurement_environment=environment,
                gpu_metrics=session.directory / "gpu-memory.jsonl", require_tree=True)
            report = dict(self._app._manual_runtime_reports.get(game_id) or {})
            from ..services.gpu_memory import launch_prefix as gpu_prefix, game_key as gpu_key
            try:
                if gpu_prefix(gpu_key(game), self._app._gpu_memory_service.root):
                    report["gpuMemoryMetrics"] = str(session.directory / "gpu-memory.jsonl")
            except Exception as error:  # noqa: BLE001 - the plan above already launches without it
                logger.warning("GPU memory metrics are not recorded for %s: %s", game_id, error)
            report.update(baselineSessionId=session.id, timestamp=datetime.now(UTC).isoformat(),
                          runner=support["runner"].get("kind", ""))
            path = self._app._runner_report_path(app_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            self._app._manual_launch_jobs[game_id] = self._app._manual_launch_executor.submit(
                self._app._manual_game_launcher.execute, plan)
            session = self._app._baseline_sessions.mark_launcher_started(
                app_id, session.id, shlex.join(str(part) for part in plan.game_command)) or session
        except Exception as error:  # noqa: BLE001 - reported to the user
            if session is not None:
                try:
                    self._app._baseline_sessions.fail(app_id, str(error), session.id)
                except Exception:  # noqa: BLE001
                    pass
            return self._measurement_rejection(game_id, app_id, kind, "manual_launch_failed",
                                               str(error) or type(error).__name__)
        self._app._active_baseline_games.add(game_id)
        self._app._baseline_statuses[game_id] = session.status
        self._app.optimizationAnalysisChanged.emit(game_id)
        logger.info("Manual measurement started: kind=%s gameId=%s session=%s runner=%s",
                    kind, game_id, session.id, support["runner"].get("kind", ""))
        return {"success": True, "status": session.status, "baselineSession": session.to_dict()}

    def manual_lifecycle_finished(self, game: Game, result: Any, error: str) -> None:
        """The tracked Manual process tree ended: finish or fail its measurement."""
        app_id = self._profile_key(game)
        session = self._app._baseline_sessions.load(app_id) if app_id else None
        if session is None or session.launcher != "Manual" or session.status not in {
            "waiting_for_launcher", "recording", "waiting_for_game_exit",
        }:
            return
        sessions = self._app._baseline_sessions
        detector = self._process_detector()
        if detector is not None:
            detector.invalidate()  # the cached list may predate the end of the tree
        running, _match = self._manual_game_running(game)
        if running:
            sessions.fail(app_id, "The game process left the tracked process tree; GameOpti cannot verify when it ends",
                          session.id)
        elif session.status == "waiting_for_launcher":
            sessions.fail(app_id, error or "The configured game executable was never observed running", session.id)
        else:
            sessions.finish_launcher_session(app_id, session.id)
        self._launcher_negative_reads.pop(game.id, None)
        self._app.optimizationAnalysisChanged.emit(game.id)

    def _cleanup_launcher_measurements(self) -> None:
        """Remove measurement variables from launcher settings once the
        session is over and the launcher has closed (retried while needed)."""
        service = getattr(self._app, "_launcher_integration", None)
        games = getattr(service, "measurement_games", None)
        if not callable(games):
            return
        now = time.monotonic()
        if now < self._launcher_cleanup_at:
            return
        self._launcher_cleanup_at = now + self.LAUNCHER_PROCESS_CHECK_SECONDS
        for game_id in games():
            game = self._app._resolve_game(game_id, show_error=False)
            if game is None:
                continue
            session = self._app._baseline_sessions.load(game.profile_key) if game.profile_key else None
            if session is not None and session.launcher and session.status in {
                "waiting_for_launcher", "recording", "waiting_for_game_exit",
            }:
                # Still measuring (also after a GameOpti restart): keep observing.
                self._app._active_baseline_games.add(game_id)
                continue
            try:
                service.end_measurement(game)
            except Exception as error:  # noqa: BLE001 - retried later
                logger.warning("Could not remove measurement settings for %s: %s", game_id, error)

    def cancelOptimizationMeasurement(self, game_id: str) -> dict[str, Any]:
        """Stop waiting for/recording a measurement. The game is not closed;
        the session ends as cancelled and its launcher settings are removed as
        soon as the launcher has closed."""
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        session = self._app._baseline_sessions.load(app_id) if app_id else None
        if game is None or session is None or session.status not in {
            "waiting_for_steam", "waiting_for_runner", "waiting_for_launcher",
            "recording", "waiting_for_game_exit",
        }:
            return {"success": False, "error": "No measurement is running for this game"}
        self._app._baseline_sessions.fail(app_id, "Recording cancelled", session.id)
        if session.launcher and session.launcher != "Manual":
            try:
                self._app._launcher_integration.end_measurement(game)
            except Exception as error:  # noqa: BLE001 - retried by the poller
                logger.warning("Could not remove measurement settings for %s: %s", game.id, error)
        logger.info("Optimization measurement cancelled: gameId=%s session=%s", game.id, session.id)
        self._app._baseline_statuses[game.id] = "failed"
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {"success": True, "status": "failed"}


    @staticmethod
    def _measurement_rejection(
        game_id: str,
        app_id: str,
        kind: str,
        guard: str,
        reason: str,
        **details: Any,
    ) -> dict[str, Any]:
        logger.warning(
            "Optimization measurement request rejected: kind=%s gameId=%s "
            "appId=%s guard=%s reason=%s",
            kind,
            game_id,
            app_id or "unresolved",
            guard,
            reason,
        )
        return {
            "success": False,
            "code": guard,
            "error": reason,
            **details,
        }

    def recordOptimizationComparison(self, game_id: str, retry: bool = False) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        baseline = self._app._baseline_sessions.load_measurement(app_id, slot="before") if app_id else None
        if baseline is None:
            return {"success": False, "error": "Record a baseline before the comparison"}
        if baseline.recorder != "VerseHUD":
            return {"success": False, "error": "Record both sessions with the same recorder."}
        # A player can change the profile or the in-game options between runs.
        active = self._active_optimization_change(game) or {}
        if active.get("kind") in BUNDLE_KINDS and self._app._baseline_sessions.load_measurement(app_id, slot="after"):
            return {"success": False, "error": "A comparison has already been saved for this settings bundle"}
        sessions = self._app._baseline_sessions
        current = sessions.load(app_id)
        if current and current.kind == "comparison":
            # "reused" tells callers that no new game launch or recording started.
            reused = {"success": True, "reused": True, "status": current.status,
                      "baselineSession": current.to_dict()}
            if current.status == "processing":
                return reused
            if current.status == "completed" and not retry:
                after = sessions.load_measurement(app_id, slot="after")
                if after is not None and Path(after.source_path).parent == current.log_directory.resolve():
                    return reused
        result = self._record_optimization_measurement(game_id, kind="comparison")
        if result.get("success"):
            self._mark_automatic_comparison_started(
                app_id,
                str(result.get("baselineSession", {}).get("id") or ""),
            )
        return result

    def _record_optimization_measurement(
        self, game_id: str, *, kind: str
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        session = None
        if game is None or not app_id or not game.library_available:
            return self._measurement_rejection(
                game_id,
                app_id,
                kind,
                "game_unavailable",
                "Baseline recording requires an available game",
            )
        current = self._app._baseline_sessions.load(app_id)
        conflict = measurement_conflict(current.status, current.kind) if current else None
        if conflict:
            return self._measurement_rejection(game_id, app_id, kind, *conflict)
        if kind == "comparison":
            detector = self._process_detector()
            if detector is not None:
                detector.invalidate()
                if detector.game_process_running(game.id) is True:
                    return self._measurement_rejection(
                        game_id, app_id, kind, "game_running",
                        "Finish the game session first, then launch the comparison.",
                    )
        if versehud.guarded(app_id, game.install_path):
            return self._measurement_rejection(game_id, app_id, kind, "anti_cheat", versehud.PROTECTED)
        if game.launcher is Launcher.HEROIC:
            return self._record_launcher_measurement(game, app_id, kind)
        from ..services.measured_optimization.manual import is_manual
        if is_manual(game):
            return self._record_manual_measurement(game, app_id, kind)
        if game.launcher is Launcher.LUTRIS:
            # The Steam runner never sees Lutris launches and the launcher
            # measurement below has only been built and checked for Heroic.
            return self._measurement_rejection(
                game_id,
                app_id,
                kind,
                "launcher_measurement_unsupported",
                self.LAUNCHER_MEASUREMENT_UNSUPPORTED,
            )
        runner_status = self._app._runner_integration.status()
        if not runner_status.installed:
            return self._measurement_rejection(
                game_id,
                app_id,
                kind,
                "runner_unavailable",
                "Install GameOpti Runner first",
            )
        try:
            if game.launcher is not Launcher.MANUAL or game.data_source.casefold() != "local":
                preflight_method = getattr(
                    self._app._runner_integration,
                    "steam_launch_option_status",
                    None,
                )
                preflight = preflight_method(game) if callable(preflight_method) else None
                if preflight is not None and preflight.configured is False:
                    return self._measurement_rejection(
                        game_id,
                        app_id,
                        kind,
                        "runner_not_configured",
                        preflight.message,
                        runnerPreflight=preflight.to_dict(),
                    )
            session = self._app._baseline_sessions.create(
                app_id,
                game.id,
                kind=kind,
                expected_runner_path=str(runner_status.path),
                expected_runner_hash=runner_status.sha256,
            )
            if kind == "baseline":
                self._app._optimization_comparisons.pop(game.id, None)
            if game.launcher is Launcher.MANUAL and game.data_source.casefold() == "local":
                self._app._runner_integration.launch_local(game)
            else:
                launch_result = self._app._game_launcher.launch(game)
                self._app._baseline_sessions.mark_steam_launched(
                    app_id, session.id, str(launch_result)
                )
            session = self._app._baseline_sessions.mark_waiting_for_runner(
                app_id, session.id
            ) or session
        except Exception as error:
            if session is not None:
                try:
                    self._app._baseline_sessions.fail(
                        app_id, str(error), session.id
                    )
                except Exception:
                    pass
            return self._measurement_rejection(
                game_id,
                app_id,
                kind,
                "session_start_failed",
                str(error) or type(error).__name__,
            )
        self._app._active_baseline_games.add(game.id)
        self._app._baseline_statuses[game.id] = session.status
        self._app.optimizationAnalysisChanged.emit(game.id)
        self._app._emit_toast(
            "Comparison recording will start with the game"
            if kind == "comparison"
            else "Baseline recording will start with the game",
            "info",
        )
        logger.info(
            "Optimization measurement session started: kind=%s gameId=%s "
            "appId=%s sessionId=%s status=%s",
            kind,
            game_id,
            app_id,
            session.id,
            session.status,
        )
        return {
            "success": True,
            "status": session.status,
            "baselineSession": session.to_dict(),
        }

    def importOptimizationBaseline(
        self, game_id: str, log_path: str, *, kind: str = "baseline"
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        if game is None or not app_id:
            return {"success": False, "error": "Select an available game"}
        active = self._active_optimization_change(game) or {}
        if kind == "comparison":
            if game_id in self._app._optimization_jobs:
                return {"success": False, "error": "Wait for the current analysis to finish"}
            baseline = self._app._baseline_sessions.load_measurement(app_id, slot="before")
            if (active and active.get("kind") not in BUNDLE_KINDS) or baseline is None:
                return {"success": False, "error": "No optimization change is pending comparison"}
            if baseline.recorder != "VerseHUD":
                return {"success": False, "error": "Record both sessions with the same recorder."}
            if self._app._baseline_sessions.load_measurement(app_id, slot="after") is not None:
                return {"success": False, "error": "A comparison has already been saved for this settings bundle"}
        elif active:
            return {
                "success": False,
                "error": "Record a comparison or revert the pending setting test first",
            }
        text = str(log_path or "").strip()
        url = QUrl(text)
        if url.isValid() and url.isLocalFile():
            text = url.toLocalFile()
        if kind == "comparison":
            if Path(text).suffix.lower() != ".gobench":
                return {"success": False, "error": "Record both sessions with the same recorder."}
            try:
                imported = self._app._mangohud_log_parser.parse(Path(text))
            except (OSError, ValueError) as error:
                return {"success": False, "error": str(error) or type(error).__name__}
            if not imported.available:
                return {"success": False, "error": "The recording is too short or not representative"}
            launch = self._app._optimization_change_service.latest_bundle(game, "launch_bundle")
            if measurement_mismatch(baseline, imported, ignore=_ignored_capture(
                    launch if launch.get("state") == "applied" else {})):
                return {"success": False, "error": "The recording does not match the baseline: "
                        "use the same game, hardware, resolution and a similar length"}
        session = None
        try:
            session = self._app._baseline_sessions.import_log(
                app_id, game.id, Path(text), kind=kind
            )
            log = self._app._baseline_sessions.newest_log(app_id)
            if log is None:
                raise ValueError("The imported recording is empty")
            self._app._mangohud_log_parser.parse(log)
            result = self.analyzeGameOptimization(game.id, str(log))
            if not result.get("success"):
                raise ValueError(str(result.get("error") or "Could not analyze the imported log"))
        except Exception as error:
            try:
                if session is not None:
                    self._app._baseline_sessions.fail(app_id, str(error), session.id)
            except Exception:
                pass
            return {"success": False, "error": str(error) or type(error).__name__}
        self._app._active_baseline_games.add(game.id)
        self._app._baseline_statuses[game.id] = session.status
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {"success": True, "status": "running", "baselineSession": session.to_dict()}

    def _poll_baseline_sessions(self) -> None:
        self._cleanup_launcher_measurements()
        for game_id in tuple(self._app._active_baseline_games):
            game = self._app._resolve_game(game_id, show_error=False)
            app_id = self._profile_key(game)
            session = self._app._baseline_sessions.load(app_id) if app_id else None
            if game is None or session is None:
                self._app._active_baseline_games.discard(game_id)
                continue
            previous = self._app._baseline_statuses.get(game_id, "")
            if session.launcher and session.status in {
                "waiting_for_launcher", "recording", "waiting_for_game_exit",
            }:
                session = self._poll_launcher_session(game, app_id, session)
            if (session.status in {"recording", "waiting_for_game_exit"} and session.started_at
                    and datetime.now(UTC) - session.started_at > timedelta(seconds=120)
                    and not self._app._baseline_sessions.newest_log(app_id)
                    and not versehud.has_state(session.log_directory, "vulkan")):
                session = self._app._baseline_sessions.fail(app_id, versehud.UNAVAILABLE, session.id) or session
            if session.status == "processing":
                log = self._app._baseline_sessions.newest_log(app_id)
                if log is not None:
                    result = (
                        {"success": True, "status": "running"}
                        if game_id in self._app._optimization_jobs
                        else self.analyzeGameOptimization(game_id, str(log))
                    )
                    if not result.get("success"):
                        session = self._app._baseline_sessions.fail(
                            app_id,
                            str(result.get("error") or "Baseline analysis failed"),
                            session.id,
                        ) or session
                elif session.finished_at and datetime.now(UTC) - session.finished_at > timedelta(seconds=5):
                    artifacts = self._app._baseline_sessions.artifact_diagnostics(
                        app_id
                    )
                    logger.error(
                        "VerseHUD baseline output missing: session=%s appId=%s "
                        "config=%s configExists=%s outputDirectory=%s "
                        "outputDirectoryExists=%s files=%s runnerCompletion=%s",
                        session.id,
                        app_id,
                        artifacts["configPath"],
                        artifacts["configExists"],
                        artifacts["outputDirectory"],
                        artifacts["outputDirectoryExists"],
                        artifacts["files"],
                        session.runner_completed_at is not None,
                    )
                    session = self._app._baseline_sessions.fail(
                        app_id,
                        versehud.UNAVAILABLE,
                        session.id,
                    ) or session
            elif session.launcher:
                # Launcher sessions end on the observed game exit (above).
                pass
            elif session.status == "recording":
                if self._app._baseline_sessions.newest_log(app_id) is not None:
                    session = self._app._baseline_sessions.mark_waiting_for_game_exit(
                        app_id, session.id
                    ) or session
                elif (
                    session.started_at
                    and datetime.now(UTC) - session.started_at > timedelta(hours=4, minutes=5)
                ):
                    session = self._app._baseline_sessions.fail(
                        app_id,
                        "Recording exceeded four hours.",
                        session.id,
                    ) or session
            elif session.status == "waiting_for_game_exit":
                log = self._app._baseline_sessions.newest_log(app_id)
                heartbeat_stale = bool(
                    session.last_heartbeat_at is None
                    or datetime.now(UTC) - session.last_heartbeat_at
                    > timedelta(seconds=RUNNER_HEARTBEAT_STALE_SECONDS)
                )
                try:
                    log_stable = bool(
                        log is not None
                        and datetime.now(UTC).timestamp() - log.stat().st_mtime >= 15
                    )
                except OSError:
                    log_stable = False
                if log_stable and heartbeat_stale:
                    session = self._app._baseline_sessions.finish_from_stable_log(
                        app_id, session.id
                    ) or session
            elif (
                session.status in {"waiting_for_steam", "waiting_for_runner"}
                and datetime.now(UTC) - session.created_at
                > timedelta(seconds=session.handshake_timeout_seconds)
            ):
                runner_path = Path(session.expected_runner_path)
                if session.runner_invocation_count:
                    failure = (
                        "GameOpti Runner was invoked but rejected the baseline "
                        f"session: {session.runner_rejection or 'reason not reported'}"
                    )
                else:
                    failure = (
                        "Steam did not invoke GameOpti Runner "
                        f"within {session.handshake_timeout_seconds} seconds"
                    )
                logger.error(
                    "Baseline runner handshake timeout: session=%s appId=%s "
                    "createdAt=%s expectedRunner=%s runnerExists=%s runnerHash=%s "
                    "runnerInvocations=%s runnerRejection=%s steamLaunch=%s "
                    "timeoutSeconds=%s activeState=%s",
                    session.id,
                    app_id,
                    session.created_at.isoformat(),
                    session.expected_runner_path or "not recorded",
                    runner_path.is_file() if session.expected_runner_path else False,
                    session.expected_runner_hash or "not recorded",
                    session.runner_invocation_count,
                    session.runner_rejection or "none observed",
                    session.steam_launch_result or "not recorded",
                    session.handshake_timeout_seconds,
                    session.status,
                )
                session = self._app._baseline_sessions.fail(
                    app_id,
                    failure,
                    session.id,
                ) or session
            if session.status != previous:
                logger.info(
                    "Baseline lifecycle: session=%s appId=%s gameId=%s status=%s "
                    "runnerPid=%s spawnedPid=%s processGroup=%s handshakeAt=%s "
                    "runnerCompletion=%s logExists=%s observed=%s reason=%s",
                    session.id,
                    app_id,
                    game_id,
                    session.status,
                    session.runner_pid,
                    session.spawned_pid,
                    session.process_group,
                    session.handshake_at.isoformat() if session.handshake_at else "not received",
                    session.runner_completed_at is not None,
                    self._app._baseline_sessions.newest_log(app_id) is not None,
                    list(session.observed_processes),
                    session.lifecycle_reason or "not reported",
                )
                self._app._baseline_statuses[game_id] = session.status
                self._app.optimizationAnalysisChanged.emit(game_id)
            if session.status in {"completed", "recorded_unrepresentative", "failed"}:
                self._app._active_baseline_games.discard(game_id)
                if session.status == "failed":
                    self._app._emit_toast(session.error or "Baseline recording failed", "error")

    def _analyze_game(
        self,
        game: Game,
        profile: GameOptimizationProfile,
        display: Any,
        system_info: Mapping[str, Any],
        log_path: Path | None,
        gamemode_available: bool,
        gamescope_available: bool,
    ) -> OptimizationAnalysis:
        app_id = self._profile_key(game)
        selected_executable = self._selected_executable(game, app_id)
        fingerprint = self._app._game_analyzer.analyze(
            game,
            system_info=system_info,
            display=display,
            category=profile.game_category,
            manual_category_override=bool(
                profile.manual_overrides.get("category")
            ),
            selected_executable=selected_executable,
            runtime_hint=self._runtime_hint(app_id, selected_executable),
        )
        measurement = (
            self._app._mangohud_log_parser.parse(log_path)
            if log_path is not None
            else self._app._baseline_sessions.load_measurement(
                app_id, slot="before"
            )
        )
        frame_rate = self._app._frame_rate_analyzer.analyze(measurement, fingerprint.system)
        bottleneck = self._app._bottleneck_analyzer.analyze(
            measurement,
            fingerprint.system,
            target_fps=profile.target_fps,
            frame_rate=frame_rate,
        )
        candidates = self._app._game_recommendation_engine.recommend(
            fingerprint,
            measurement,
            bottleneck,
            profile,
            gamemode_available=gamemode_available,
            gamescope_available=gamescope_available,
        )
        settings, _ = self._app._game_settings_advisor.analyze(
            game,
            fingerprint,
            measurement,
            bottleneck,
            frame_rate,
        )
        # Scans the game folder here, off the UI thread, and caches the answer.
        supports_upscaling(game, getattr(self._app._game_settings_advisor, "knowledge", None))
        return OptimizationAnalysis(
            fingerprint,
            measurement,
            bottleneck,
            candidates,
            frame_rate,
            settings,
        )

    def _selected_executable(self, game: Game, app_id: str) -> str:
        resolver = self._app._executable_resolver
        candidates: list[str] = [game.executable_path]
        try:
            candidates.append(
                self._app._optiscaler_service.profile_repository.load(app_id).executable
            )
        except Exception:
            pass
        for candidate in candidates:
            if candidate and resolver.validate_selected(game, candidate) is not None:
                return candidate
        resolution = resolver.resolve(game)
        return (
            resolution.selected.relative_path
            if resolution.reliable and resolution.selected is not None
            else ""
        )

    @staticmethod
    def _runtime_label(tool_name: str) -> str:
        folded = tool_name.casefold()
        if "ge-proton" in folded or "proton-ge" in folded:
            return tool_name
        if "cachy" in folded and "proton" in folded:
            return tool_name
        if "proton" in folded:
            return tool_name
        return ""

    def _runtime_hint(
        self, app_id: str, selected_executable: str
    ) -> DetectedValue | None:
        if not app_id or not selected_executable.casefold().endswith(".exe"):
            return None
        report_path = self._app._runner_report_path(app_id)
        try:
            if report_path.stat().st_size > 1024 * 1024:
                return None
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, Mapping) or str(payload.get("appId") or "") != app_id:
            return None
        command = payload.get("steamCommand")
        values = command if isinstance(command, list) else []
        for raw in values:
            path = Path(str(raw))
            if path.name.casefold() != "proton":
                continue
            label = self._runtime_label(path.parent.name)
            if label:
                evidence = DetectionEvidence(
                    "runner launch report",
                    f"Steam selected {path.parent.name}",
                    0.98,
                )
                return DetectedValue(
                    label, 0.98, "last verified Steam LaunchPlan", (evidence,)
                )
        return DetectedValue(
            "Windows game using Steam compatibility layer",
            0.85,
            "resolved PE executable",
        )

    def _poll_analysis_jobs(self) -> None:
        for game_id in tuple(self._pending_bundle_checks):
            game = self._app._resolve_game(game_id, show_error=False)
            if game is None:
                self._pending_bundle_checks.discard(game_id)
            else:
                self._finish_settings_bundle(game, self._profile_key(game))
        for game_id, future in tuple(self._app._optimization_jobs.items()):
            if not future.done():
                continue
            self._app._optimization_jobs.pop(game_id, None)
            try:
                analysis = future.result()
            except Exception as error:
                logger.exception("Game analysis failed for %s", game_id)
                game = self._app._resolve_game(game_id, show_error=False)
                key = self._profile_key(game)
                session = self._app._baseline_sessions.load(key) if key else None
                if session and session.status == "processing":
                    self._app._baseline_sessions.fail(key, str(error), session.id)
                self._app._optimization_analyses[game_id] = {
                    "success": False,
                    "status": "failed",
                    "error": str(error) or type(error).__name__,
                }
                self._app._emit_toast("Game analysis failed", "error")
            else:
                payload = analysis.to_dict()
                payload.update({"success": True, "status": "completed"})
                # The worker may have written the texts in another language.
                self._analysis_languages.pop(game_id, None)
                self._app._optimization_analyses[game_id] = analysis
                game = self._app._resolve_game(game_id, show_error=False)
                app_id = self._profile_key(game)
                session = self._app._baseline_sessions.load(app_id) if app_id else None
                toast_message = "Game analysis completed"
                toast_level = "success"
                if session is not None and session.status == "processing" and session.kind == "comparison":
                    log = self._app._baseline_sessions.newest_log(app_id)
                    if log is None or analysis.measurement is None or Path(analysis.measurement.source_path) != log.resolve():
                        session = None
                if session is not None and session.status == "processing":
                    if analysis.measurement is not None and analysis.measurement.available:
                        if session.kind == "comparison":
                            before = self._app._baseline_sessions.load_measurement(
                                app_id, slot="before"
                            )
                            self._app._baseline_sessions.save_measurement(
                                app_id, analysis.measurement, slot="after"
                            )
                            if before is not None:
                                self._app._optimization_comparisons[game_id] = (
                                    compare_measurements(
                                        before,
                                        analysis.measurement,
                                        before_frame_rate=self._app._frame_rate_analyzer.analyze(
                                            before, analysis.fingerprint.system
                                        ),
                                        after_frame_rate=analysis.frame_rate,
                                    )
                                )
                            self._complete_automatic_experiment(
                                game_id, app_id, session.id, analysis
                            )
                        else:
                            self._app._baseline_sessions.save_measurement(
                                app_id, analysis.measurement, slot="before"
                            )
                            self._app._optimization_comparisons.pop(game_id, None)
                        self._app._baseline_sessions.complete(app_id, session.id)
                        toast_message = "Comparison measurement saved" if session.kind == "comparison" else "Baseline recorded"
                    elif analysis.measurement is not None and analysis.measurement.samples > 0:
                        if session.kind == "comparison":
                            before = self._app._baseline_sessions.load_measurement(
                                app_id, slot="before"
                            )
                            self._app._baseline_sessions.save_measurement(
                                app_id, analysis.measurement, slot="after"
                            )
                            if before is not None:
                                self._app._optimization_comparisons[game_id] = (
                                    compare_measurements(before, analysis.measurement)
                                )
                            self._complete_automatic_experiment(
                                game_id, app_id, session.id, analysis
                            )
                        reason = (
                            "Baseline recorded, but the measurement was not representative "
                            "enough for automatic optimization. Repeat the test during "
                            "representative gameplay."
                        )
                        self._app._baseline_sessions.mark_unrepresentative(
                            app_id, session.id, reason
                        )
                        toast_message = reason
                        toast_level = "warning"
                    else:
                        self._app._baseline_sessions.fail(
                            app_id,
                            "No usable frames remain after trimming the recording.",
                            session.id,
                        )
                        toast_message = (
                            "No usable frames remain after trimming the recording."
                        )
                        toast_level = "error"
                if game is not None and session is not None and session.status == "processing" and session.kind == "comparison":
                    active = self._active_optimization_change(game) or {}
                    if active.get("kind") in BUNDLE_KINDS and analysis.measurement is not None:
                        if not analysis.measurement.samples:
                            self._app._baseline_sessions.save_measurement(app_id, analysis.measurement, slot="after")
                        self._pending_bundle_checks.add(game_id)
                        self.cause_plans.verify(game, app_id, session)
                measured = getattr(self._app, "_measured_optimization", None)
                if measured is not None and game is not None and session is not None and session.status == "processing":
                    measured.on_measurement_processed(game, app_id, session)
                if app_id and getattr(
                    self._app, "_optimization_analysis_persistence_enabled", False
                ):
                    try:
                        self._app._optimization_analysis_repository.save(
                            app_id, analysis
                        )
                        self._analysis_cache_states[game_id] = "current"
                    except (OSError, ValueError) as error:
                        logger.warning(
                            "Could not persist optimization analysis for %s: %s",
                            game_id,
                            error,
                        )
                self._app._emit_toast(toast_message, toast_level)
            self._app.optimizationAnalysisChanged.emit(game_id)

    def getGameOptimizationAnalysis(self, game_id: str) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        session = self._app._baseline_sessions.load(app_id) if app_id else None
        if session is not None and session.status in {
            "waiting_for_steam", "waiting_for_runner", "waiting_for_launcher", "recording",
            "waiting_for_game_exit", "processing"
        }:
            self._app._active_baseline_games.add(game_id)
            self._app._baseline_statuses.setdefault(game_id, session.status)
        if (
            session is not None
            and session.status == "processing"
            and game_id not in self._app._optimization_jobs
            and not isinstance(
                self._app._optimization_analyses.get(game_id), OptimizationAnalysis
            )
        ):
            log = self._app._baseline_sessions.newest_log(app_id)
            if log is not None:
                self.analyzeGameOptimization(game_id, str(log))
        if game_id in self._app._optimization_jobs:
            return {
                "success": True,
                "status": "running",
                "gameId": game_id,
                "baselineSession": session.to_dict() if session else {},
            }
        value = self._app._optimization_analyses.get(game_id)
        if value is None and game is not None and app_id:
            value = self._restore_persisted_analysis(game, app_id)
        elif (
            isinstance(value, OptimizationAnalysis)
            and not value.baseline_stale
            and game is not None
            and app_id
            and self._app._optimization_analysis_persistence_enabled
            and self._active_optimization_change(game) is None
            and self._cached_settings_changed(value.settings)
        ):
            self._app._optimization_analyses.pop(game_id, None)
            value = self._restore_persisted_analysis(game, app_id)
        if isinstance(value, OptimizationAnalysis):
            if (game is not None and self._active_optimization_change(game) is None
                    and self._cached_settings_changed(value.settings)):
                value = self._app._optimization_analyses[game_id] = self._reread_settings(game, value)
            if game is not None:
                translated = self._in_current_language(game, value)
                if translated is not value:
                    value = self._app._optimization_analyses[game_id] = translated
            result = value.to_dict()
            result.update({"success": True, "status": "completed"})
            result["analysisCacheState"] = self._analysis_cache_states.get(
                game_id, "current"
            )
            result["baselineSession"] = session.to_dict() if session else {}
            before = self._app._baseline_sessions.load_measurement(
                app_id, slot="before"
            ) if app_id else None
            after = self._app._baseline_sessions.load_measurement(
                app_id, slot="after"
            ) if app_id else None
            comparison = self._app._optimization_comparisons.get(game_id)
            if comparison is None and before is not None and after is not None:
                comparison = compare_measurements(
                    before,
                    after,
                    before_frame_rate=self._app._frame_rate_analyzer.analyze(
                        before, value.fingerprint.system
                    ),
                    after_frame_rate=self._app._frame_rate_analyzer.analyze(
                        after, value.fingerprint.system
                    ),
                )
                self._app._optimization_comparisons[game_id] = comparison
            result["beforeMeasurement"] = before.to_dict() if before else {}
            result["afterMeasurement"] = after.to_dict() if after else {}
            result["comparison"] = comparison.to_dict() if comparison else {}
            active = self._active_optimization_change(game)
            result["candidates"] = [
                candidate for candidate in result["candidates"] if not candidate.get("configAdapter")
            ]
            result["appliedChange"] = dict(active or {})
            if game is not None:
                service = self._app._optimization_change_service
                latest = service.latest_settings_bundle(game)
                if latest:
                    result["settingsBundle"] = latest
                error = self._bundle_check_errors.get(game_id)
                if (not error and latest.get("state") == "conflict"
                        and self._app._baseline_sessions.load_measurement(app_id, slot="before") is None):
                    error = str(SettingsConflict(latest.get("conflict") or []))
                if error:
                    result["settingsBundleError"] = error
                elif active and active.get("kind") in BUNDLE_KINDS and after is not None:
                    self._pending_bundle_checks.add(game_id)
                    result["settingsBundleWaiting"] = True

            result["automaticOptimization"] = self._automatic_optimization_state(
                game, app_id, value
            )
            return result
        if isinstance(value, Mapping):
            result = dict(value)
            result["baselineSession"] = session.to_dict() if session else {}
            return result
        return {
            "success": True,
            "status": "not_analyzed",
            "gameId": game_id,
            "baselineSession": session.to_dict() if session else {},
        }

    def _automatic_optimization_state(
        self,
        game: Game,
        app_id: str,
        analysis: OptimizationAnalysis,
    ) -> dict[str, Any]:
        repository = getattr(self._app, "_automatic_optimization_repository", None)
        registry = getattr(self._app, "_runtime_candidate_registry", None)
        if repository is None or registry is None:
            return {}
        profile = self._app._optimization_profile_repository.load(app_id)
        gamemode, gamescope = self._app._runtime_tool_detector.detect()
        document = repository.load(app_id)
        plan = registry.plan(
            analysis,
            profile,
            gamemode_available=gamemode.available,
            gamescope_available=gamescope.available,
            history=tuple(document.get("history", ())),
        ).to_dict()
        plan["session"] = dict(document.get("session") or {})
        plan["history"] = list(document.get("history") or ())
        plan["hasPendingChange"] = bool(self._active_optimization_change(game))
        return plan

    def _mark_automatic_comparison_started(
        self, app_id: str, measurement_session_id: str
    ) -> None:
        repository = getattr(self._app, "_automatic_optimization_repository", None)
        if repository is None or not measurement_session_id:
            return
        document = repository.load(app_id)
        session = document.get("session")
        if not isinstance(session, Mapping):
            return
        state = str(session.get("state") or "")
        result = session.get("result")
        retry_inconclusive = bool(
            state == "result_ready"
            and isinstance(result, Mapping)
            and str(result.get("outcome") or "") == "insufficient_data"
        )
        if state not in {"candidate_applied", "comparison_recording"} and not retry_inconclusive:
            return
        repository.mark_comparison_recording(
            app_id,
            str(session.get("id") or ""),
            measurement_session_id,
        )

    def _complete_automatic_experiment(
        self,
        game_id: str,
        app_id: str,
        measurement_session_id: str,
        analysis: OptimizationAnalysis,
    ) -> None:
        repository = getattr(self._app, "_automatic_optimization_repository", None)
        evaluator = getattr(self._app, "_automatic_optimization_evaluator", None)
        if repository is None or evaluator is None:
            return
        document = repository.load(app_id)
        session = document.get("session")
        if not isinstance(session, Mapping):
            return
        if (
            str(session.get("state") or "") != "comparison_recording"
            or str(session.get("comparisonSessionId") or "")
            != measurement_session_id
        ):
            return
        before_payload = session.get("originalBaseline")
        candidate = session.get("candidate")
        problem_payload = session.get("problem")
        if not all(
            isinstance(item, Mapping)
            for item in (before_payload, candidate, problem_payload)
        ):
            repository.fail(
                app_id,
                str(session.get("id") or ""),
                "The Automatic Optimization session is incomplete",
            )
            return
        before = PerformanceMeasurement.from_dict(before_payload)
        after = analysis.measurement
        if after is None:
            return
        try:
            report = json.loads(
                self._app._runner_report_path(app_id).read_text(encoding="utf-8")
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            report = {}
        verified, activation_reason = verify_runtime_activation(
            str(candidate.get("id") or ""),
            report if isinstance(report, Mapping) else {},
            measurement_session_id,
        )
        from ..services.automatic_optimization import OptimizationProblem

        problem = OptimizationProblem(
            str(problem_payload.get("kind") or "insufficient_data"),
            float(problem_payload.get("confidence") or 0.0),
            str(problem_payload.get("target") or ""),
            tuple(str(item) for item in problem_payload.get("evidence", ())),
            tuple(str(item) for item in problem_payload.get("limitations", ())),
        )
        result = evaluator.evaluate(
            problem,
            before,
            after,
            activation_verified=verified,
            activation_reason=activation_reason,
            before_frame_rate=self._app._frame_rate_analyzer.analyze(
                before, analysis.fingerprint.system
            ),
            after_frame_rate=analysis.frame_rate,
        )
        repository.mark_result(
            app_id,
            str(session.get("id") or ""),
            result,
            after,
        )

    def _finish_automatic_session_for_change(
        self, app_id: str, change_id: str, action: str
    ) -> None:
        repository = getattr(self._app, "_automatic_optimization_repository", None)
        if repository is None or not app_id:
            return
        document = repository.load(app_id)
        session = document.get("session")
        if not isinstance(session, Mapping):
            return
        if str(session.get("candidateChangeId") or "") != change_id:
            return
        repository.finish(
            app_id,
            str(session.get("id") or ""),
            action=action,
        )

    def _restore_persisted_analysis(
        self, game: Game, app_id: str
    ) -> OptimizationAnalysis | None:
        if not self._app._optimization_analysis_persistence_enabled:
            return None
        cached = self._app._optimization_analysis_repository.load(app_id)
        if cached is None or cached.fingerprint.game_id != game.id:
            return None
        reasons = list(cached.stale_reasons)
        root_valid = True
        try:
            current_root = game.install_path.resolve(strict=True)
            cached_root = Path(cached.fingerprint.game_root).resolve(strict=True)
            if current_root != cached_root:
                reasons.append("The game installation path changed after analysis")
                root_valid = False
        except OSError:
            reasons.append("The analyzed game path is no longer available")
            root_valid = False
        executable = Path(cached.fingerprint.main_executable)
        if cached.fingerprint.main_executable and not executable.is_file():
            reasons.append("The analyzed executable is no longer available")

        active_change = self._active_optimization_change(game)
        settings_changed = (
            active_change is None and self._cached_settings_changed(cached.settings)
        )
        restored = cached
        if settings_changed and root_valid:
            try:
                refreshed_settings, _unused = self._app._game_settings_advisor.analyze(
                    game,
                    cached.fingerprint,
                    None,
                    cached.bottleneck,
                    cached.frame_rate,
                )
                refreshed_settings = replace(
                    refreshed_settings,
                    message=(
                        "The graphics configuration changed after the saved baseline. "
                        "Settings were refreshed; record a new baseline before using "
                        "measured Automatic recommendations."
                    ),
                    recommendation_state="baseline_stale",
                )
                restored = replace(cached, settings=refreshed_settings, candidates=())
            except (OSError, ValueError) as error:
                logger.warning(
                    "Could not refresh stale settings analysis for %s: %s",
                    game.id,
                    error,
                )
            reasons.append("Graphics settings changed after the saved baseline")
        if reasons:
            restored = replace(
                restored,
                candidates=(),
                baseline_stale=True,
                stale_reasons=tuple(dict.fromkeys(reasons)),
            )
            cache_state = "stale"
        else:
            cache_state = "cached"
        self._app._optimization_analyses[game.id] = restored
        self._analysis_cache_states[game.id] = cache_state
        if restored != cached:
            try:
                self._app._optimization_analysis_repository.save(app_id, restored)
            except (OSError, ValueError) as error:
                logger.warning(
                    "Could not update persisted optimization analysis for %s: %s",
                    game.id,
                    error,
                )
        return restored

    @staticmethod
    def _cached_settings_changed(settings: Any) -> bool:
        expected: dict[str, str] = {}
        for item in settings.detected:
            if item.file and item.config_sha256:
                expected[item.file] = item.config_sha256
        for raw_path, digest in expected.items():
            path = Path(raw_path)
            try:
                if path.is_symlink() or not path.is_file():
                    return True
                current = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                return True
            if current != digest:
                return True
        return False

    def startAutomaticOptimization(
        self, game_id: str, candidate_id: str = ""
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not app_id or not isinstance(analysis, OptimizationAnalysis):
            return {
                "success": False,
                "error": "Analyze the game and record a representative baseline first",
            }
        if analysis.baseline_stale or analysis.measurement is None or not analysis.measurement.available:
            return {
                "success": False,
                "error": "Automatic Optimization requires a current representative baseline",
            }
        if self._active_optimization_change(game) is not None:
            return {
                "success": False,
                "error": "Finish the current comparison cycle before starting Automatic Optimization",
            }
        measured = getattr(self._app, "_measured_optimization", None)
        if measured is not None:
            from ..services.measured_optimization import ACTIVE
            if measured.store.workflow(app_id).get("state") in ACTIVE:
                return {"success": False, "error": "A measured optimization is already in progress for this game"}
        profile = self._app._optimization_profile_repository.load(app_id)
        gamemode, gamescope = self._app._runtime_tool_detector.detect()
        document = self._app._automatic_optimization_repository.load(app_id)
        plan = self._app._runtime_candidate_registry.plan(
            analysis,
            profile,
            gamemode_available=gamemode.available,
            gamescope_available=gamescope.available,
            history=tuple(document.get("history", ())),
        )
        selected = next(
            (
                item for item in plan.available
                if not candidate_id or str(item.get("id") or "") == candidate_id
            ),
            None,
        )
        if selected is None:
            return {"success": False, "error": plan.message}
        before = self._app._baseline_sessions.load_measurement(app_id, slot="before")
        if before is None or not before.available:
            return {
                "success": False,
                "error": "The original representative baseline is unavailable",
            }
        if before.to_dict() != analysis.measurement.to_dict():
            return {
                "success": False,
                "error": "The saved baseline changed after analysis; analyze the game again",
            }
        session: Mapping[str, Any] | None = None
        try:
            session = self._app._automatic_optimization_repository.create(
                app_id,
                game.id,
                plan,
                before,
                selected,
            )
            definition = self._app._runtime_candidate_registry.get(
                str(selected.get("id") or "")
            )
            candidate = definition.as_profile_candidate(profile, plan.problem)
            applied = self._apply_runtime_profile_candidate(
                game, app_id, candidate
            )
            if not applied.get("success"):
                raise RuntimeError(str(applied.get("error") or "Candidate apply failed"))
            change = applied.get("change") or {}
            session = self._app._automatic_optimization_repository.mark_applied(
                app_id,
                str(session.get("id") or ""),
                str(change.get("id") or ""),
            )
        except Exception as error:
            if session is not None:
                try:
                    self._app._automatic_optimization_repository.fail(
                        app_id,
                        str(session.get("id") or ""),
                        str(error) or type(error).__name__,
                    )
                except Exception:
                    pass
            return {"success": False, "error": str(error) or type(error).__name__}
        self._app.optimizationAnalysisChanged.emit(game_id)
        return {"success": True, "automaticSession": dict(session)}

    def _apply_runtime_profile_candidate(
        self,
        game: Game,
        app_id: str,
        candidate: OptimizationCandidate,
    ) -> dict[str, Any]:
        if self._active_optimization_change(game) is not None:
            return {
                "success": False,
                "error": "Finish the current comparison cycle before applying another change",
            }
        previous_profile = self._app._optimization_profile_repository.load(app_id)
        profile = previous_profile
        if candidate.id == "gamemode_runtime":
            profile = replace(profile, gamemode_enabled=True)
        elif candidate.id == "gamemode_cpu_schedule":
            profile = replace(profile, preset="custom", gamemode_enabled=True)
        elif candidate.id == "gamescope_gpu_scaling":
            width, height = candidate.proposed_value.split("x", 1)
            profile = replace(
                profile,
                preset="custom",
                gamescope_enabled=True,
                gamescope_mode="performance",
                gamescope_input_width=int(width),
                gamescope_input_height=int(height),
            )
        elif candidate.id == "quiet_fps_target":
            profile = replace(
                profile,
                preset="custom",
                target_fps_mode="manual",
                target_fps=int(candidate.proposed_value.split()[0]),
            )
        else:
            return {"success": False, "error": "Unsupported runtime recommendation"}
        path = self._app._optimization_profile_repository.save(profile)
        try:
            manifest = self._app._optimization_change_service.record_runtime_change(
                game, candidate, previous_profile, profile
            )
        except Exception:
            self._app._optimization_profile_repository.save(previous_profile)
            raise
        self._app._optimization_applied_changes[game.id] = dict(manifest)
        self._app._baseline_sessions.clear_measurement(app_id, slot="after")
        self._app._optimization_comparisons.pop(game.id, None)
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {
            "success": True,
            "profilePath": str(path),
            "change": manifest,
        }

    def applyOptimizationCandidate(
        self, game_id: str, candidate_id: str
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not app_id or not isinstance(analysis, OptimizationAnalysis):
            return {"success": False, "error": "Analyze the game before applying a recommendation"}
        active = self._active_optimization_change(game)
        if active is not None:
            return {
                "success": False,
                "error": (
                    "Finish the current comparison cycle by keeping or reverting "
                    "the existing change"
                ),
            }
        candidate = next(
            (item for item in analysis.candidates if item.id == candidate_id),
            None,
        )
        if candidate is None:
            return {"success": False, "error": "Optimization candidate is no longer available"}
        try:
            if candidate.files_to_modify:
                return self._apply_file_candidate(game, app_id, candidate)
            return self._apply_runtime_profile_candidate(game, app_id, candidate)
        except Exception as error:
            return {"success": False, "error": str(error) or type(error).__name__}

    @property
    def cause_plans(self) -> CausePlanController:
        return CausePlanController(self._app)

    def _settings_game_running(self, game: Game) -> bool:
        detector = self._process_detector()
        if detector is None:
            return True
        detector.invalidate(game.id)
        if manual_mod.is_manual(game) and self._manual_game_running(game)[0] is True:
            return True
        return detector.game_process_running(game.id) is not False

    def _settings_plan(
        self, game_id: str, goal: str, target_fps: int, preferences: bool,
    ) -> tuple[dict[str, Any], tuple[OptimizationCandidate, ...]]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not app_id or not isinstance(analysis, OptimizationAnalysis):
            return {}, ()
        if goal not in {"quality", "performance"} or not 0 <= target_fps <= 1000:
            raise ValueError("Invalid settings goal or FPS target")
        baseline = self._app._baseline_sessions.load_measurement(app_id, slot="before")
        default_target = settings_target_fps(analysis.fingerprint)
        target = target_fps or default_target
        findings = diagnosis_ids(analysis.bottleneck)
        advisor = self._app._game_settings_advisor
        active = self._active_optimization_change(game) or {}
        stale = analysis.baseline_stale or (not active and self._cached_settings_changed(analysis.settings))
        settings, candidates = advisor.analyze(
            game, analysis.fingerprint, None if stale else baseline, analysis.bottleneck,
            analysis.frame_rate, goal=goal, target_fps=target, include_preferences=preferences, allow_unmeasured=True,
        )
        target_met = bool(not stale and baseline and baseline.available and meets_fps_target(baseline, target))
        versehud_baseline = bool(not stale and baseline and baseline.available and baseline.recorder == "VerseHUD")
        try_performance = bool(
            goal == "quality" and settings.recommendation_state == "goal_no_changes"
            and advisor.analyze(
                game, analysis.fingerprint, None if stale else baseline, analysis.bottleneck,
                analysis.frame_rate, goal="performance", target_fps=target,
                include_preferences=preferences, allow_unmeasured=True,
            )[1]
        )
        changes = [candidate.to_dict() for candidate in candidates]
        token = hashlib.sha256(json.dumps([
            game_id, goal, target, preferences, baseline.to_dict() if baseline else None, changes,
        ], sort_keys=True).encode()).hexdigest() if changes else ""
        return {
            "state": "target_met" if target_met else settings.recommendation_state,
            "defaultTarget": default_target,
            "changes": changes,
            "manualLevers": [] if target_met else [
                tip.to_dict() for tip in advisor.manual_levers(
                    game, analysis.fingerprint, goal=goal, dlss_mod=self._dlss_mod(game))
            ],
            "throughputOnly": "frame_pacing_problem" in findings and not {
                "cpu_bottleneck", "gpu_bottleneck", "vram_pressure", "ram_pressure",
            }.intersection(findings),
            "suggestedCap": suggested_fps_cap(baseline, analysis.bottleneck) if not stale else 0,
            "tryPerformance": try_performance,
            "benchmarkHint": str(game.steam_app_id or "") == "1091500",
            "canApply": bool(changes and not active),
            "canCompare": versehud_baseline,
            "token": token,
        }, candidates

    def _dlss_mod(self, game: Game) -> str:
        """A mod that lets this game offer DLSS or FSR 4 on other graphics cards."""
        helixsr = getattr(self._app, "_helixsr_service", None)
        enabler = getattr(self._app, "_dlss_enabler_service", None)
        try:
            way = helixsr.installed_way(game) if helixsr else ""
            if way:
                return f"helixsr-{way}"
            status = enabler.status(game, include_anti_cheat=False) if enabler else {}
            if all(status.get(name) for name in ("active", "installed", "selected")) and not status.get("drift"):
                return "dlss-enabler"
        except Exception as error:  # noqa: BLE001 - only the hint depends on it
            logger.debug("DLSS mod detection failed for %s: %s", game.id, error)
        return ""

    def getSettingsPlan(self, game_id: str, goal: str, target_fps: int, preferences: bool) -> dict[str, Any]:
        try:
            plan, _ = self._settings_plan(game_id, goal, target_fps, preferences)
            return plan
        except (OSError, ValueError, RuntimeError) as error:
            return {"error": str(error)}

    def applySettingsPlan(
        self, game_id: str, goal: str, target_fps: int, preferences: bool, token: str,
        *, compare: bool = False,
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"success": False, "error": "Game is unavailable"}
        app_id = self._profile_key(game)
        try:
            plan, candidates = self._settings_plan(game_id, goal, target_fps, preferences)
            if not plan.get("canApply") or not token or token != plan["token"]:
                raise RuntimeError("The settings plan changed. Review it before applying.")
            if compare and not plan["canCompare"]:
                raise RuntimeError("Record a baseline before the comparison")
            return self._write_settings(game, app_id, candidates, compare=compare)
        except (OSError, ValueError, RuntimeError) as error:
            return {"success": False, "error": str(error)}

    def _write_settings(
        self, game: Game, app_id: str, candidates: tuple[OptimizationCandidate, ...], *, compare: bool,
    ) -> dict[str, Any]:
        sessions = self._app._baseline_sessions
        current = sessions.load(app_id)
        if current and measurement_conflict(current.status, current.kind):
            return {"success": False, "error": "Wait for the current measurement to finish"}
        if self._active_optimization_change(game):
            return {"success": False, "error": "Finish the current comparison cycle before applying another change"}
        try:
            manifest = self._app._optimization_change_service.apply_bundle(
                game, candidates, game_running=self._settings_game_running(game), compare=compare,
            )
            sessions.clear_measurement(app_id, slot="after")
        except (OSError, ValueError, RuntimeError) as error:
            return {"success": False, "error": str(error)}
        self._app._optimization_applied_changes[game.id] = dict(manifest)
        self._app._optimization_comparisons.pop(game.id, None)
        self._bundle_check_errors.pop(game.id, None)
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {"success": True, "change": manifest}

    def _finish_settings_bundle(self, game: Game, app_id: str) -> None:
        """Judge the pending settings and launch changes with one comparison."""
        active = self._active_optimization_change(game) or {}
        sessions = self._app._baseline_sessions
        before = sessions.load_measurement(app_id, slot="before")
        after = sessions.load_measurement(app_id, slot="after")
        if active.get("kind") not in BUNDLE_KINDS or before is None or after is None:
            self._pending_bundle_checks.discard(game.id)
            return
        service = self._app._optimization_change_service
        launch = service.latest_bundle(game, "launch_bundle")
        launch = launch if launch.get("state") == "applied" else {}
        cap = next((int(item.get("value") or 0) for item in launch.get("items") or ()
                    if item.get("id") == "fps_cap"), 0)
        verdict = settings_bundle_verdict(before, after, fps_cap=cap, ignore=_ignored_capture(launch))
        launch_verdict = verdict
        activation = launch.get("activation") or {}
        # An imported recording has no launch report: it is judged on its metrics.
        if launch and not (activation.get("verified") or activation.get("imported")):
            launch_verdict = {**verdict, "keep": False, "reason": "activation_unverified"}
        settings = active if active.get("kind") == "settings_bundle" else {}
        settings_verdict = verdict
        chosen = settings.get("settings") or ()
        if (verdict["reason"] == "no_clear_gain" and chosen
                and all(item.get("expectedEffect") == PREFERENCE_EFFECT for item in chosen)):
            # Visual preferences are chosen for the look; only a regression undoes them.
            settings_verdict = {**verdict, "keep": True, "reason": "preference"}
        if ((settings and not settings_verdict["keep"]) or (launch and not launch_verdict["keep"])) \
                and self._settings_game_running(game):
            return
        self._pending_bundle_checks.discard(game.id)
        # A part finished by an earlier, interrupted attempt of this comparison.
        kept = any(
            part.get("state") == "kept" and part.get("before_measurement") == before.to_dict()
            for part in (service.latest_bundle(game, kind) for kind in BUNDLE_KINDS))
        try:
            # Check both parts before finishing either, so that one failing part
            # does not leave the other one half of the way.
            if settings:
                service.check_bundle(game, settings, reverting=not settings_verdict["keep"])
            if launch and not launch_verdict["keep"]:
                self.cause_plans.check_revert(game, launch)
            if settings:
                if settings_verdict["keep"]:
                    service.keep(game, settings["id"], comparison=settings_verdict,
                                 before_measurement=before.to_dict(), after_measurement=after.to_dict())
                    kept = True
                else:
                    service.revert(game, settings["id"], comparison=settings_verdict)
            if launch:
                if launch_verdict["keep"]:
                    service.finish_launch_change(game, launch["id"], "kept", comparison=launch_verdict)
                    service.update_launch_change(game, launch["id"], before_measurement=before.to_dict())
                    kept = True
                else:
                    self.cause_plans.revert(game, launch["id"], launch_verdict)
        except SettingsConflict as error:
            # The user changed a tested setting in the game: this comparison proves nothing.
            message = str(error)
            try:
                service.close_conflicting_change(game, settings["id"], error)
            except (OSError, ValueError) as failure:
                self._bundle_check_errors[game.id] = f"{message}\n{failure}"
                self._app.optimizationAnalysisChanged.emit(game.id)
                return
            if launch:
                try:
                    self.cause_plans.revert(game, launch["id"], {**verdict, "keep": False, "reason": "insufficient_data"})
                except (OSError, ValueError, RuntimeError) as failure:
                    message = f"{message}\n{failure}"
            self._forget_conflicting_test(game, app_id, message)
            return
        except (OSError, ValueError, RuntimeError) as error:
            self._bundle_check_errors[game.id] = str(error)
            self._app._optimization_applied_changes.pop(game.id, None)
            self._app.optimizationAnalysisChanged.emit(game.id)
            return
        if kept:
            sessions.save_measurement(app_id, after, slot="before")
        sessions.clear_measurement(app_id, slot="after")
        self._app._optimization_applied_changes.pop(game.id, None)
        self._app._optimization_comparisons.pop(game.id, None)
        self.analyzeGameOptimization(game.id)
        self._app.optimizationAnalysisChanged.emit(game.id)

    def _forget_conflicting_test(self, game: Game, app_id: str, message: str) -> None:
        """Both recordings describe settings that no longer exist; ask for a new baseline."""
        for slot in ("before", "after"):
            self._app._baseline_sessions.clear_measurement(app_id, slot=slot)
        self._pending_bundle_checks.discard(game.id)
        self._bundle_check_errors[game.id] = message
        self._app._optimization_applied_changes.pop(game.id, None)
        self._app._optimization_comparisons.pop(game.id, None)
        self._app.optimizationAnalysisChanged.emit(game.id)
        self.analyzeGameOptimization(game.id)

    def applySettingsSelection(self, game_id: str, selections: Any) -> dict[str, Any]:
        """Write several chosen settings at once, without a benchmark."""

        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not app_id or not isinstance(analysis, OptimizationAnalysis):
            return {"success": False, "error": "Analyze the game before applying a setting test"}
        try:
            candidates = tuple(
                self._app._game_settings_advisor.manual_candidate(
                    analysis.settings, str(item["instanceId"]), str(item["value"]))
                for item in selections
            )
            return self._write_settings(game, app_id, candidates, compare=False)
        except Exception as error:  # noqa: BLE001 - shown to the user
            return {"success": False, "error": str(error) or type(error).__name__}

    def getSettingsSupport(self, game_id: str) -> dict[str, Any]:
        """Games whose settings file is documented as unreadable, known before analysis."""

        game = self._app._resolve_game(game_id, show_error=False)
        app_id = str(getattr(game, "steam_app_id", "") or "")
        documents = self._app._game_settings_advisor.knowledge.documents
        unsupported = bool(app_id) and any(
            app_id in item.steam_app_ids and item.kind == "game" and item.config_format == "none"
            for item in documents)
        return {"unsupported": unsupported}

    def _reread_settings(self, game: Game, analysis: OptimizationAnalysis) -> OptimizationAnalysis:
        """Current values and hashes; an older recording no longer describes them."""

        try:
            settings, _ = self._app._game_settings_advisor.analyze(
                game, analysis.fingerprint, None, analysis.bottleneck, analysis.frame_rate)
        except (OSError, ValueError) as error:
            logger.warning("Could not reread the settings of %s: %s", game.id, error)
            return analysis
        measured = bool(analysis.measurement and analysis.measurement.available)
        return replace(analysis, settings=settings, candidates=(),
                       baseline_stale=analysis.baseline_stale or measured)

    def _in_current_language(self, game: Game, analysis: OptimizationAnalysis) -> OptimizationAnalysis:
        """Setting names and reasons are written in one language; rebuild them after a switch."""

        language = current_language()
        if self._analysis_languages.get(game.id) == language:
            return analysis
        try:
            settings, _ = self._app._game_settings_advisor.analyze(
                game, analysis.fingerprint, None if analysis.baseline_stale else analysis.measurement,
                analysis.bottleneck, analysis.frame_rate)
        except (OSError, ValueError) as error:
            logger.warning("Could not translate the analysis for %s: %s", game.id, error)
            return analysis
        self._analysis_languages[game.id] = language
        if analysis.settings.recommendation_state == "baseline_stale":
            settings = replace(settings, message=analysis.settings.message, recommendation_state="baseline_stale")
        return replace(analysis, settings=settings)

    def previewGameSettingChange(
        self, game_id: str, instance_id: str, proposed_value: str
    ) -> dict[str, Any]:
        analysis = self._app._optimization_analyses.get(game_id)
        if not isinstance(analysis, OptimizationAnalysis):
            return {"success": False, "error": "Analyze the game before previewing a setting test"}
        try:
            candidate = self._app._game_settings_advisor.manual_candidate(
                analysis.settings, instance_id, proposed_value
            )
            setting = next(
                item
                for item in analysis.settings.detected
                if item.instance_id == instance_id
            )
        except (ValueError, StopIteration) as error:
            return {"success": False, "error": str(error) or "Setting is unavailable"}
        result = candidate.to_dict()
        result.update({
            "success": True,
            "settingInstanceId": setting.instance_id,
            "automaticRecommended": setting.automatically_recommended,
            "automaticReason": setting.automatic_reason,
            "manualTestAvailable": True,
            "backupAvailable": True,
            "aggressive": proposed_value != setting.suggested_value,
        })
        return result

    def applyGameSettingChange(
        self, game_id: str, instance_id: str, proposed_value: str
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        app_id = self._profile_key(game)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not app_id or not isinstance(analysis, OptimizationAnalysis):
            return {"success": False, "error": "Analyze the game before applying a setting test"}
        try:
            candidate = self._app._game_settings_advisor.manual_candidate(
                analysis.settings, instance_id, proposed_value
            )
            return self._write_settings(game, app_id, (candidate,), compare=False)
        except Exception as error:
            return {"success": False, "error": str(error) or type(error).__name__}

    def _apply_file_candidate(
        self, game: Game, app_id: str, candidate: OptimizationCandidate
    ) -> dict[str, Any]:
        analysis = self._app._optimization_analyses.get(game.id)
        if isinstance(analysis, OptimizationAnalysis) and analysis.baseline_stale:
            return {
                "success": False,
                "error": "Record a new representative baseline after the graphics settings change",
            }
        before = self._app._baseline_sessions.load_measurement(app_id, slot="before")
        if before is None or not before.available:
            return {
                "success": False,
                "error": "Record a representative baseline before applying a setting test",
            }
        if self._active_optimization_change(game) is not None:
            return {
                "success": False,
                "error": "Finish the current comparison cycle before applying another change",
            }
        manifest = self._app._optimization_change_service.apply(game, candidate)
        self._app._baseline_sessions.clear_measurement(app_id, slot="after")
        self._app._optimization_comparisons.pop(game.id, None)
        self._app._optimization_applied_changes[game.id] = dict(manifest)
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {"success": True, "change": manifest}

    def _active_optimization_change(self, game: Game | None) -> dict[str, Any] | None:
        if game is None:
            return None
        cached = self._app._optimization_applied_changes.get(game.id)
        if isinstance(cached, Mapping) and cached.get("state") == "applied":
            return dict(cached)
        active = self._app._optimization_change_service.active_change(game)
        if active is not None:
            self._app._optimization_applied_changes[game.id] = dict(active)
        return active

    def revertOptimizationChange(
        self, game_id: str, change_id: str
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"success": False, "error": "Game is unavailable"}
        active = self._active_optimization_change(game) or {}
        measured = getattr(self._app, "_measured_optimization", None)
        if active.get("kind") == "measured_experiment" and measured is not None:
            workflow = measured.store.workflow(self._profile_key(game))
            return (measured.revert(game_id) if workflow.get("state") == "result_ready"
                    else measured.cancel(game_id))
        service = self._app._optimization_change_service
        launch = service.latest_bundle(game, "launch_bundle")
        if launch.get("id") == change_id and launch.get("state") in {"applied", "kept"}:
            return self._revert_launch_change(game, launch)
        latest = service.latest_settings_bundle(game) if not active else {}
        kept_bundle = latest.get("id") == change_id and latest.get("state") == "kept"
        if kept_bundle or active.get("kind") == "settings_bundle":
            session = self._app._baseline_sessions.load(self._profile_key(game))
            if session and measurement_conflict(session.status, session.kind):
                return {"success": False, "error": "Wait for the current measurement to finish"}
            if self._settings_game_running(game):
                return {"success": False, "error": "The game is running"}
        try:
            if active.get("kind") == "runtime_profile":
                manifest = self._app._optimization_change_service.runtime_change(
                    game, change_id
                )
                previous = GameOptimizationProfile.from_dict(
                    manifest["before_profile"],
                    expected_app_id=self._profile_key(game),
                )
                current = self._app._optimization_profile_repository.load(
                    self._profile_key(game)
                )
                if current.to_dict() != manifest["after_profile"]:
                    raise RuntimeError(
                        "The optimization profile changed outside this recommendation"
                    )
                self._app._optimization_profile_repository.save(previous)
                try:
                    manifest = self._app._optimization_change_service.mark_runtime_reverted(
                        game, change_id
                    )
                except Exception:
                    self._app._optimization_profile_repository.save(current)
                    raise
            else:
                manifest = self._app._optimization_change_service.revert(
                    game, change_id
                )
        except SettingsConflict as error:
            self._finish_automatic_session_for_change(self._profile_key(game), change_id, "reverted")
            self._forget_conflicting_test(game, self._profile_key(game), str(error))
            return {"success": False, "error": str(error)}
        except Exception as error:
            return {"success": False, "error": str(error) or type(error).__name__}
        self._pending_bundle_checks.discard(game_id)
        self._bundle_check_errors.pop(game_id, None)
        self._finish_automatic_session_for_change(
            self._profile_key(game), change_id, "reverted"
        )
        self._app._optimization_applied_changes.pop(game_id, None)
        app_id = self._profile_key(game)
        if app_id:
            sessions = self._app._baseline_sessions
            if kept_bundle and manifest.get("before_measurement"):
                self._restore_bundle_baseline(game, app_id, latest, "launch_bundle")
            sessions.clear_measurement(app_id, slot="after")
        self._app._optimization_comparisons.pop(game_id, None)
        self._app.optimizationAnalysisChanged.emit(game_id)
        self.analyzeGameOptimization(game_id)
        return {"success": True, "change": manifest}

    def _revert_launch_change(self, game: Game, launch: Mapping[str, Any]) -> dict[str, Any]:
        app_id = self._profile_key(game)
        sessions = self._app._baseline_sessions
        session = sessions.load(app_id)
        if session and measurement_conflict(session.status, session.kind):
            return {"success": False, "error": "Wait for the current measurement to finish"}
        try:
            manifest = self.cause_plans.revert(game, str(launch["id"]))
        except Exception as error:  # noqa: BLE001 - reported to the user
            return {"success": False, "error": str(error) or type(error).__name__}
        self._bundle_check_errors.pop(game.id, None)
        self._app._optimization_applied_changes.pop(game.id, None)
        self._app._optimization_comparisons.pop(game.id, None)
        if launch.get("state") == "kept" and launch.get("before_measurement"):
            self._restore_bundle_baseline(game, app_id, launch, "settings_bundle")
        sessions.clear_measurement(app_id, slot="after")
        self._app.optimizationAnalysisChanged.emit(game.id)
        self.analyzeGameOptimization(game.id)
        return {"success": True, "change": manifest}

    def _restore_bundle_baseline(
        self, game: Game, app_id: str, reverted: Mapping[str, Any], other_kind: str,
    ) -> None:
        """Bring back the baseline of a reverted kept bundle, if it still applies.

        It does not when the other bundle was added or removed since it was
        recorded: then no measurement describes the current setup.
        """
        sessions = self._app._baseline_sessions
        other = self._app._optimization_change_service.latest_bundle(game, other_kind)
        kept_at = str(reverted.get("kept_at") or "")
        other_kept = str(other.get("kept_at") or "")
        was_active = bool(
            other_kept and other_kept < kept_at
            and other.get("before_measurement") != reverted.get("before_measurement")
            and not (other.get("state") == "reverted" and str(other.get("reverted_at") or "") < kept_at))
        if was_active != (other.get("state") == "kept"):
            sessions.clear_measurement(app_id, slot="before")
            return
        sessions.save_measurement(
            app_id, PerformanceMeasurement.from_dict(reverted["before_measurement"]), slot="before")

    def keepOptimizationChange(
        self, game_id: str, change_id: str
    ) -> dict[str, Any]:
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"success": False, "error": "Game is unavailable"}
        active = self._active_optimization_change(game) or {}
        if active.get("id") != change_id or active.get("state") != "applied":
            return {"success": False, "error": "No matching active change exists"}
        if active.get("kind") in BUNDLE_KINDS:
            return {"success": False, "error": "Record a comparison to verify this settings bundle"}
        if active.get("kind") == "measured_experiment" and getattr(self._app, "_measured_optimization", None) is not None:
            return self._app._measured_optimization.keep(game_id, "keep_unevaluated")
        app_id = self._profile_key(game)
        automatic_repository = getattr(
            self._app, "_automatic_optimization_repository", None
        )
        if automatic_repository is not None and app_id:
            automatic_session = automatic_repository.load(app_id).get("session")
            if (
                isinstance(automatic_session, Mapping)
                and str(automatic_session.get("candidateChangeId") or "")
                == change_id
            ):
                if str(automatic_session.get("state") or "") != "result_ready":
                    return {
                        "success": False,
                        "error": (
                            "Record and evaluate a representative comparison "
                            "before keeping this optimization"
                        ),
                    }
                automatic_result = automatic_session.get("result")
                if (
                    not isinstance(automatic_result, Mapping)
                    or str(automatic_result.get("outcome") or "")
                    == "insufficient_data"
                ):
                    return {
                        "success": False,
                        "error": (
                            "The comparison is inconclusive; retry it or revert "
                            "the optimization"
                        ),
                    }
        try:
            before = self._app._baseline_sessions.load_measurement(
                app_id, slot="before"
            ) if app_id else None
            after = self._app._baseline_sessions.load_measurement(
                app_id, slot="after"
            ) if app_id else None
            comparison = self._app._optimization_comparisons.get(game_id)
            manifest = self._app._optimization_change_service.keep(
                game,
                change_id,
                comparison=comparison.to_dict() if comparison else None,
                before_measurement=before.to_dict() if before else None,
                after_measurement=after.to_dict() if after else None,
            )
            if app_id and after is not None and after.available:
                self._app._baseline_sessions.save_measurement(
                    app_id, after, slot="before"
                )
            if app_id:
                self._app._baseline_sessions.clear_measurement(app_id, slot="after")
        except Exception as error:
            return {"success": False, "error": str(error) or type(error).__name__}
        self._finish_automatic_session_for_change(app_id, change_id, "kept")
        self._app._optimization_applied_changes.pop(game_id, None)
        self._app._optimization_comparisons.pop(game_id, None)
        self._app.optimizationAnalysisChanged.emit(game_id)
        self.analyzeGameOptimization(game_id)
        return {"success": True, "change": manifest}

    def _optimization_options(self, options: Mapping[str, Any]) -> OptimizationOptions:
        def option(*names: str, default: Any = None) -> Any:
            for name in names:
                if name in options:
                    return options[name]
            return default

        fps_value = option("fpsLimit", "fps_limit")
        fps_limit = int(fps_value) if fps_value not in (None, "", 0, "0") else None
        return OptimizationOptions(
            profile=self._app._coerce_enum(
                OptimizationProfile, str(option("profile", default="Balanced"))
            ),
            gamemode=self._app._coerce_bool(
                option("gamemode", "gameMode", default=True)
            ),
            gamescope=self._app._coerce_bool(option("gamescope", default=False)),
            fps_limit=fps_limit,
            adaptive_sync=self._app._coerce_bool(
                option("adaptiveSync", "adaptive_sync", default=True)
            ),
            cursor_grab=self._app._coerce_bool(
                option("cursorGrab", "cursor_grab", default=False)
            ),
            cpu_performance_profile=self._app._coerce_bool(
                option("cpuPerformanceProfile", "cpu_performance_profile", default=False)
            ),
            memory_monitoring=self._app._coerce_bool(
                option("memoryMonitoring", "memory_monitoring", default=True)
            ),
            optiscaler=self._app._coerce_bool(
                option("optiscaler", "optiScaler", default=False)
            ),
        )

    def _optimization_displays(self) -> list[Any]:
        # instance() returns any QCoreApplication subclass, so check capability
        # rather than None.  from_application only calls instance methods
        # (screens/primaryScreen), so a non-GUI application raises a catchable
        # AttributeError rather than segfaulting -- but the guard keeps this
        # consistent with the other application lookups.
        application = QGuiApplication.instance()
        if not isinstance(application, QGuiApplication):
            return []
        try:
            return list(self._app._display_detector.from_application(application))
        except Exception as error:
            logger.warning("Could not detect displays: %s", error)
            return []

    def _optimization_display_for(self, display_id: str) -> Any | None:
        displays = self._app._optimization_displays()
        return next(
            (display for display in displays if display.display_id == display_id),
            next(
                (display for display in displays if display.primary),
                displays[0] if displays else None,
            ),
        )

    def _optimization_profile_from_payload(
        self, app_id: str, values: Mapping[str, Any]
    ) -> GameOptimizationProfile:
        base = self._app._optimization_profile_repository.load(app_id)
        aliases = {
            "gameCategory": "game_category", "userGoal": "user_goal",
            "targetDisplayId": "target_display_id", "targetFpsMode": "target_fps_mode",
            "targetFps": "target_fps", "gamemodeEnabled": "gamemode_enabled",
            "gamescopeEnabled": "gamescope_enabled", "gamescopeMode": "gamescope_mode",
            "gamescopeInputWidth": "gamescope_input_width",
            "gamescopeInputHeight": "gamescope_input_height",
            "gamescopeOutputWidth": "gamescope_output_width",
            "gamescopeOutputHeight": "gamescope_output_height",
            "gamescopeRefreshRate": "gamescope_refresh_rate",
            "gamescopeFullscreen": "gamescope_fullscreen",
            "gamescopeScaler": "gamescope_scaler", "gamescopeFilter": "gamescope_filter",
            "gamescopeWindowMode": "gamescope_window_mode",
            "gamescopeSharpness": "gamescope_sharpness",
            "gamescopeAdaptiveSync": "gamescope_adaptive_sync",
            "gamescopeGrabKeyboard": "gamescope_grab_keyboard",
            "gamescopeHdr": "gamescope_hdr",
            **_GAMESCOPE_DESKTOP_ALIASES,
            "manualOverrides": "manual_overrides", "lastRecommendation": "last_recommendation",
        }
        data = base.to_dict()
        runtime_keys = {
            "targetFpsMode", "target_fps_mode", "targetFps", "target_fps",
            "gamemodeEnabled", "gamemode_enabled", "gamescopeEnabled",
            "gamescope_enabled", "gamescopeMode", "gamescope_mode",
            "gamescopeInputWidth", "gamescope_input_width",
            "gamescopeInputHeight", "gamescope_input_height",
            "gamescopeOutputWidth", "gamescope_output_width",
            "gamescopeOutputHeight", "gamescope_output_height",
            "gamescopeRefreshRate", "gamescope_refresh_rate",
            "gamescopeFullscreen", "gamescope_fullscreen",
            "gamescopeScaler", "gamescope_scaler",
            "gamescopeFilter", "gamescope_filter",
            "gamescopeWindowMode", "gamescope_window_mode",
            "gamescopeSharpness", "gamescope_sharpness",
            "gamescopeAdaptiveSync", "gamescope_adaptive_sync",
            "gamescopeGrabKeyboard", "gamescope_grab_keyboard",
            "gamescopeHdr", "gamescope_hdr",
            "gamescopeSharpnessPercent",
            *_GAMESCOPE_DESKTOP_ALIASES, *GAMESCOPE_DESKTOP_FIELDS,
        }
        if "preset" not in values and runtime_keys.intersection(values):
            data["preset"] = "custom"
        for key, value in values.items():
            normalized = aliases.get(str(key), str(key))
            if normalized in data and normalized not in {"schema_version", "app_id", "updated_at"}:
                data[normalized] = value
        # The desktop slider shows 0 % (least) .. 100 % (most); Gamescope's
        # CLI is inverted (0 sharpest .. 20 softest).
        if "gamescopeSharpnessPercent" in values:
            data["gamescope_sharpness"] = sharpness_percent_to_cli(
                values["gamescopeSharpnessPercent"]
            )
        # Callers that only know the legacy fullscreen boolean (Desktop Mode)
        # keep their meaning: True -> fullscreen, False -> borderless.
        if not {"gamescopeWindowMode", "gamescope_window_mode"}.intersection(values):
            for key in ("gamescopeFullscreen", "gamescope_fullscreen"):
                if key in values:
                    data["gamescope_window_mode"] = (
                        "fullscreen" if self._app._coerce_bool(values[key]) else "borderless"
                    )
        # QML numbers arrive as float (e.g. 10.0); only whole, finite numbers
        # become the canonical integers. Everything else is rejected clearly.
        for name in self._INTEGER_PROFILE_FIELDS:
            data[name] = self._whole_number(data[name], name)
        data.update(
            {
                "schema_version": base.schema_version,
                "app_id": app_id,
                "updated_at": datetime.now(UTC),
            }
        )
        profile = GameOptimizationProfile.from_dict(data, expected_app_id=app_id)
        display = self._app._optimization_display_for(profile.target_display_id)
        gamemode, gamescope = self._app._runtime_tool_detector.detect()
        return self._app._optimization_advisor.resolve_preset(
            profile,
            display,
            gamemode_available=gamemode.available,
            gamescope_available=gamescope.available,
            measurements=self._saved_session_performance(app_id),
            system_info=self._app._system_info,
            accepted_results=self._accepted_results(app_id, profile.preset),
        ).profile

    def _accepted_results(self, app_id: str, preset: str) -> dict[str, Any]:
        """Kept, verified local results for the goal of this preset (never Custom)."""
        measured = getattr(self._app, "_measured_optimization", None)
        if measured is None or preset == "custom":
            return {}
        from ..services.measured_optimization import GOALS
        goal = preset if preset in GOALS else ""
        try:
            if preset == "automatic":
                # The goal of the newest result the owner kept for this game.
                history = measured.store.load(app_id)["history"]
                goal = next((str(item.get("goal")) for item in reversed(history)
                             if item.get("userAction") == "kept" and item.get("goal") in GOALS), "")
            return measured.accepted_for(app_id, goal) if goal else {}
        except Exception as error:  # noqa: BLE001 - evidence is optional
            logger.warning("Could not read measured results for %s: %s", app_id, error)
            return {}

    def _saved_session_performance(
        self, app_id: str
    ) -> SessionPerformanceData | None:
        if self._app._optimization_analysis_persistence_enabled:
            saved_analysis = self._app._optimization_analysis_repository.load(app_id)
            if saved_analysis is not None and saved_analysis.baseline_stale:
                return None
        measurement = self._app._baseline_sessions.load_measurement(
            app_id, slot="before"
        )
        if measurement is None or not measurement.available:
            return None
        return SessionPerformanceData(
            average_fps=measurement.average_fps,
            one_percent_low_fps=measurement.one_percent_low_fps,
            frametime_ms=measurement.average_frametime_ms,
            gpu_usage_percent=measurement.gpu_usage_percent,
            cpu_usage_percent=measurement.cpu_usage_percent,
            vram_used_mb=measurement.vram_used_mb,
        )

    def _legacy_hud_notice(self, app_id: str) -> dict[str, bool]:
        """Read only the two flags needed for the migration notice."""
        path = self._app._optimization_profile_repository.root / app_id / "mangohud.json"
        try:
            if not path.is_file() or path.is_symlink() or path.stat().st_size > 256 * 1024:
                return {}
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        if not isinstance(data, dict) or data.get("enabled") is not True:
            return {}
        limit = data.get("fps_limit")
        return {"enabled": True, "limited": type(limit) is int and limit > 0}

    def _optimization_profile_to_qml(
        self, profile: GameOptimizationProfile, custom_launch: Any = None, *,
        game: Game | None = None, scope_draft: Any = None, draft: bool = False,
    ) -> dict[str, Any]:
        displays = self._app._optimization_displays()
        display = self._app._optimization_display_for(profile.target_display_id)
        measurements = self._saved_session_performance(profile.app_id)
        recommendation = self._app._optimization_advisor.recommend(
            profile,
            display,
            measurements,
            system_info=self._app._system_info,
        )
        if draft and profile.preset == "custom" and profile.target_fps_mode == "automatic":
            profile = replace(profile, target_fps=recommendation.target_fps)
        gamemode, gamescope = self._app._runtime_tool_detector.detect()
        if game is None:
            game = next((item for item in self._app._domain_games.values()
                         if self._profile_key(item) == profile.app_id), None)
        root = self._app._optimization_profile_repository.root
        runtime_profile, scope, scope_warning = aqueous.select_scope(
            profile, root=root, selection=scope_draft, allow_aqueous=aqueous.supports_game(game),
            gamescope_available=gamescope.available, probe_aqueous=True,
        )
        scope_details = self._scope_details(game, profile.app_id, {**scope, "scope": scope["selected"]}, scope["available"])
        preset_plan = self._app._optimization_advisor.resolve_preset(
            profile,
            display,
            gamemode_available=gamemode.available,
            gamescope_available=gamescope.available,
            measurements=measurements,
            system_info=self._app._system_info,
            accepted_results=self._accepted_results(profile.app_id, profile.preset),
        )
        try:
            optiscaler_profile = self._app._optiscaler_service.profile_repository.load(
                profile.app_id
            )
            optiscaler_override = (
                optiscaler_profile.proton_override
                if optiscaler_profile.enabled
                and optiscaler_profile.installation_state == "installed"
                else ""
            )
        except (OSError, ValueError, OptiScalerError):
            optiscaler_override = ""
        proton_tweaks_error = ""
        try:
            proton_environment = self._app._proton_tweaks_repository.environment(profile.app_id)
        except (OSError, ValueError, ProtonTweaksError) as error:
            proton_environment = {}
            proton_tweaks_error = str(error)
        fg_resolved = frame_generation_resolve(profile.app_id,
            self._app._optiscaler_service.profile_repository.root, inherited={**os.environ, **proton_environment},
            gamescope=scope["effective"] == "gamescope")
        plan = self._app._optimization_launch_planner.build(
            runtime_profile, ["%command%"], gamemode=gamemode, gamescope=gamescope,
            optiscaler_override=optiscaler_override,
            post_processing_environment=self._post_environment(profile.app_id),
            frame_generation_environment=fg_resolved.environment,
            frame_generation_prefix=fg_resolved.prefix,
            frame_generation_report=fg_resolved.report(),
            existing_wine_overrides=os.environ.get("WINEDLLOVERRIDES", ""),
            proton_environment=proton_environment,
            custom_launch=custom_launch if custom_launch is not None else self._custom_launch(profile.app_id),
            existing_environment=os.environ,
            allow_placeholder=True,
            # Same plan as game-optimization-run builds for the Steam launch.
            gamemode_preload_client=game is None or game.launcher is Launcher.STEAM,
        )
        plan = aqueous.wrap_plan(plan, scope, profile.app_id, root=root, environment=os.environ, prepare_host=False)
        if scope_warning:
            plan = replace(plan, warnings=(*plan.warnings, scope_warning))
        runner = self._app._runner_integration.status()
        data = profile.to_dict()
        data.update({
            "success": True, "schemaVersion": profile.schema_version,
            "appId": profile.app_id, "gameCategory": profile.game_category,
            "userGoal": profile.user_goal, "targetDisplayId": profile.target_display_id,
            "targetFpsMode": profile.target_fps_mode, "targetFps": profile.target_fps,
            "gamemodeEnabled": profile.gamemode_enabled,
            "gamescopeEnabled": profile.gamescope_enabled,
            "gamescopeMode": profile.gamescope_mode,
            "gamescopeInputWidth": profile.gamescope_input_width,
            "gamescopeInputHeight": profile.gamescope_input_height,
            "gamescopeOutputWidth": profile.gamescope_output_width,
            "gamescopeOutputHeight": profile.gamescope_output_height,
            "gamescopeRefreshRate": profile.gamescope_refresh_rate,
            "gamescopeFullscreen": profile.gamescope_fullscreen,
            "gamescopeScaler": profile.gamescope_scaler,
            "gamescopeFilter": profile.gamescope_filter,
            "gamescopeWindowMode": profile.gamescope_window_mode,
            "gamescopeSharpness": profile.gamescope_sharpness,
            "gamescopeAdaptiveSync": profile.gamescope_adaptive_sync,
            "gamescopeGrabKeyboard": profile.gamescope_grab_keyboard,
            "gamescopeHdr": profile.gamescope_hdr,
            **{_camel(name): getattr(profile, name) for name in GAMESCOPE_DESKTOP_FIELDS},
            "gamescopeSharpnessPercent": sharpness_cli_to_percent(profile.gamescope_sharpness),
            # Display-only: the launcher always uses the argv list of the plan.
            "gamescopeArguments": [_display_path(value) for value in plan.gamescope_wrapper[1:-1]],
            "gamescopeSteamLaunchOptions": (
                _display_path(shlex.join(["gamescope", *plan.gamescope_wrapper[1:-1]])) + " -- %command%"
                if plan.gamescope_wrapper else ""
            ),
            "gamescopeHdrReadiness": self._gamescope_hdr_readiness(gamescope),
            "gamescopeTestRunning": self._app._gamescope_test_run.running,
            "manualOverrides": dict(profile.manual_overrides),
            "lastRecommendation": dict(profile.last_recommendation),
            "updatedAt": profile.updated_at.astimezone(UTC).isoformat(),
            "displays": [item.to_dict() for item in displays],
            "recommendation": recommendation.to_dict(),
            "presetPlan": preset_plan.to_dict(),
            "categoryClassification": {
                "value": profile.game_category,
                "source": (
                    "manual override"
                    if profile.manual_overrides.get("category")
                    else "saved profile"
                    if profile.game_category != "unknown"
                    else "not detected"
                ),
                "confidence": (
                    1.0
                    if profile.manual_overrides.get("category")
                    else 0.75
                    if profile.game_category != "unknown"
                    else 0.0
                ),
                "manualOverride": bool(profile.manual_overrides.get("category")),
            },
            "gamemode": gamemode.to_dict(), "gamescope": gamescope.to_dict(),
            "compositor": scope["selected"],
            "effectiveCompositor": scope["effective"],
            "compositorWarning": scope_warning,
            "compositorExplicit": scope["explicit"],
            "scopeProfile": scope_details,
            "launchPlan": {**plan.to_dict(), "compositor": scope["selected"],
                           "effectiveCompositor": scope["effective"]},
            "planSource": self._plan_source(profile.app_id, plan, draft or custom_launch is not None, game),
            "launchPlanText": shlex.join(plan.diagnostic_command),
            "legacyHud": self._legacy_hud_notice(profile.app_id),
            "fpsLimitOwner": plan.fps_limit_owner,
            "steamLaunchCommand": (
                self._app._runner_integration.steam_command(profile.app_id)
                if profile.app_id.isdecimal()
                else ""
            ),
            "localGame": not profile.app_id.isdecimal(),
            "launcherGame": profile.app_id.startswith(("heroic-", "lutris-")),
            "runner": runner.to_dict(),
            "profilePath": str(self._app._optimization_profile_repository.path(profile.app_id)),
            "protonTweaksError": proton_tweaks_error,
            "renderingSummary": (
                "Gamescope chooses the render and output size automatically"
                if profile.gamescope_input_auto and profile.gamescope_output_auto
                else f"The game will render at {profile.gamescope_input_width}×{profile.gamescope_input_height} "
                f"and display at {profile.gamescope_output_width}×{profile.gamescope_output_height}"
            ),
            "protonOverrides": [
                f"{key}={value}"
                for key, value in sorted(plan.environment.items())
            ],
        })
        return data

    def _provider_launch_preview(
        self, game: Game, options: OptimizationOptions
    ) -> str:
        for method_name in (
            "preview_command",
            "generate_command_preview",
            "build_launch_preview",
            "generate_launch_preview",
            "build_launch_command",
            "generate_launch_command",
        ):
            method = getattr(self._app._optimization_provider, method_name, None)
            if not callable(method):
                continue
            try:
                result = method(game, options)
            except TypeError:
                result = method(options)
            if isinstance(result, str):
                return result
            for attribute in ("preview", "command", "command_preview"):
                value = getattr(result, attribute, None)
                if isinstance(value, str):
                    return value
        raise AttributeError("optimization provider cannot build a launch preview")
