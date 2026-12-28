"""Safe, non-blocking Steam process launch helpers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Mapping

from game_optimization_linux.models import Game, Launcher


class SteamLaunchError(RuntimeError):
    """A user-readable launch precondition or process error."""


_SANDBOX_RUNTIME_ENVIRONMENT_KEYS = frozenset(
    {
        "FLATPAK_ID",
        "FLATPAK_SANDBOX_DIR",
        "GIO_EXTRA_MODULES",
        "GI_TYPELIB_PATH",
        "GST_PLUGIN_PATH",
        "GST_PLUGIN_SYSTEM_PATH",
        "LD_AUDIT",
        "LD_LIBRARY_PATH",
        "LD_PRELOAD",
        "LIBGL_DRIVERS_PATH",
        "MESA_LOADER_DRIVER_OVERRIDE",
        "PYTHONHOME",
        "PYTHONPATH",
        "QML2_IMPORT_PATH",
        "QT_PLUGIN_PATH",
        "VK_ADD_LAYER_PATH",
        "VK_DRIVER_FILES",
        "VK_ICD_FILENAMES",
        "VK_INSTANCE_LAYERS",
        "VK_LAYER_PATH",
        "VK_LOADER_LAYERS_DISABLE",
        "VK_LOADER_LAYERS_ENABLE",
        "container",
    }
)
_SANDBOX_RUNTIME_ENVIRONMENT_PREFIXES = (
    "PRESSURE_VESSEL_",
    "STEAM_RUNTIME_",
)


def _sandbox_runtime_environment_keys(
    environment: Mapping[str, str],
) -> tuple[str, ...]:
    return tuple(
        sorted(
            key
            for key in environment
            if key in _SANDBOX_RUNTIME_ENVIRONMENT_KEYS
            or key.startswith(_SANDBOX_RUNTIME_ENVIRONMENT_PREFIXES)
        )
    )


@dataclass(frozen=True, slots=True)
class SteamLaunchPlan:
    """Shell-free launch description that can accept future tool stages."""

    executable: str
    arguments: tuple[str, ...]
    environment: Mapping[str, str]
    steam_type: str
    app_id: str

    @property
    def command(self) -> list[str]:
        return [self.executable, *self.arguments]

    def to_dict(self) -> dict[str, Any]:
        return {
            "executable": self.executable,
            "arguments": list(self.arguments),
            "environment": dict(self.environment),
            "steamType": self.steam_type,
            "appId": self.app_id,
        }


def uses_flatpak_steam(game: Game) -> bool:
    source = game.data_source.strip().casefold()
    if source == "steam flatpak":
        return True
    paths = (game.library_path, game.install_path)
    return any(
        path is not None
        and ".var" in Path(path).parts
        and "com.valvesoftware.Steam" in Path(path).parts
        for path in paths
    )


def build_steam_launch_command(
    game: Game,
    *,
    which: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """Validate a game and return an argv list suitable for ``Popen``."""

    if game.launcher is not Launcher.STEAM:
        raise SteamLaunchError("The selected entry is not a Steam game")
    app_id = str(game.steam_app_id or "").strip()
    if not app_id.isascii() or not app_id.isdecimal() or int(app_id) <= 0:
        raise SteamLaunchError("Invalid Steam AppID")
    try:
        installed = game.install_path.is_dir()
    except OSError:
        installed = False
    if not installed:
        raise SteamLaunchError("Game installation directory not found")

    if uses_flatpak_steam(game):
        executable = which("flatpak")
        if not executable:
            raise SteamLaunchError("Flatpak executable not found")
        return [executable, "run", "com.valvesoftware.Steam", "-applaunch", app_id]

    executable = which("steam")
    if not executable:
        raise SteamLaunchError("Steam executable not found")
    return [executable, "-applaunch", app_id]


def build_steam_launch_plan(
    game: Game,
    *,
    which: Callable[[str], str | None] = shutil.which,
) -> SteamLaunchPlan:
    """Build the complete argv/environment plan without executing it."""

    command = build_steam_launch_command(game, which=which)
    app_id = str(game.steam_app_id or "").strip()
    steam_type = "flatpak" if uses_flatpak_steam(game) else "native"
    environment: dict[str, str] = {}
    return SteamLaunchPlan(
        executable=command[0],
        arguments=tuple(command[1:]),
        environment=environment,
        steam_type=steam_type,
        app_id=app_id,
    )


class SteamLauncher:
    """Start Steam without waiting for it and without invoking a shell."""

    def __init__(
        self,
        *,
        which: Callable[[str], str | None] = shutil.which,
        popen: Callable[..., Any] = subprocess.Popen,
        host_service: object | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        self._which = which
        self._popen = popen
        self._host_service = host_service
        self._environment = os.environ if environment is None else environment

    def _host_which(self, name: str) -> str | None:
        if self._host_service is None or name not in {"steam", "flatpak"}:
            return self._which(name)
        query = getattr(self._host_service, "tool_info", None)
        if not callable(query):
            return None
        try:
            steam = query("steam")
        except Exception:
            return None
        if not isinstance(steam, Mapping):
            return None
        if name == "steam" and steam.get("native_available") is True:
            return str(steam.get("executable") or "steam")
        if name == "flatpak" and steam.get("flatpak_available") is True:
            return "flatpak"
        return None

    def build_command(self, game: Game) -> list[str]:
        return build_steam_launch_command(game, which=self._host_which)

    def build_plan(
        self, game: Game
    ) -> SteamLaunchPlan:
        return build_steam_launch_plan(game, which=self._host_which)

    def launch_plan(self, plan: SteamLaunchPlan) -> list[str]:
        command = plan.command
        environment = os.environ.copy()
        environment.update(plan.environment)
        launch_command = list(command)
        if str(self._environment.get("FLATPAK_ID", "")).strip():
            spawn = self._which("flatpak-spawn")
            if not spawn:
                raise SteamLaunchError("flatpak-spawn is unavailable in the sandbox")
            host_environment = [
                f"--env={key}={value}" for key, value in sorted(plan.environment.items())
            ]
            sandbox_unsets = [
                f"--unset-env={key}"
                for key in _sandbox_runtime_environment_keys(self._environment)
            ]
            launch_command = [
                spawn,
                "--host",
                *sandbox_unsets,
                *host_environment,
                *command,
            ]
        try:
            self._popen(
                launch_command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
                env=environment,
            )
        except OSError as error:
            raise SteamLaunchError(f"Could not start Steam: {error}") from error
        return launch_command

    def launch(
        self, game: Game
    ) -> list[str]:
        return self.launch_plan(self.build_plan(game))


__all__ = [
    "SteamLaunchError",
    "SteamLauncher",
    "SteamLaunchPlan",
    "build_steam_launch_command",
    "build_steam_launch_plan",
    "uses_flatpak_steam",
]
