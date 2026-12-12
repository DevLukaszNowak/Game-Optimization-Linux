"""Atomic installation of the narrow host components shipped by the Flatpak."""

from __future__ import annotations

from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import stat
import tempfile
from typing import Mapping


APP_ID = "io.github.DevVoidPL.GameOptimizationLinux"
HOST_COMPONENT_DIRECTORY = Path(".local/share/game-optimization-linux/bin")


class HostBootstrapError(RuntimeError):
    """A safe, user-facing failure while installing host components."""


@dataclass(frozen=True, slots=True)
class HostBootstrapResult:
    attempted: bool
    changed: tuple[str, ...]
    target_directory: Path | None


def host_home_directory(
    environment: Mapping[str, str] | None = None,
    *,
    uid: int | None = None,
) -> Path:
    """Return the real host home, not Flatpak's redirected XDG directory."""

    values = os.environ if environment is None else environment
    if str(values.get("FLATPAK_ID", "")).strip():
        try:
            record = pwd.getpwuid(os.getuid() if uid is None else int(uid))
        except (KeyError, OSError) as error:
            raise HostBootstrapError(
                "Could not determine the host home directory"
            ) from error
        candidate = Path(record.pw_dir)
    else:
        candidate = Path(str(values.get("HOME", "")).strip() or Path.home())
    if not candidate.is_absolute() or candidate == Path("/"):
        raise HostBootstrapError("The host home directory is invalid")
    return candidate


def default_runner_path(
    environment: Mapping[str, str] | None = None,
) -> Path:
    values = os.environ if environment is None else environment
    if not values.get("FLATPAK_ID"):
        image = Path(values.get("APPIMAGE", ""))
        if image.is_absolute() and image.is_file() and os.access(image, os.X_OK):
            return image
        installed = shutil.which("game-optimization-run", path=values.get("PATH"))
        if installed:
            return Path(installed)
    return host_home_directory(environment) / HOST_COMPONENT_DIRECTORY / "game-optimization-run"


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _is_current(data: bytes, target: Path) -> bool:
    try:
        target_info = target.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(target_info.st_mode) or stat.S_ISLNK(target_info.st_mode):
        return False
    try:
        return bool(target_info.st_mode & 0o111) and hashlib.sha256(data).hexdigest() == _digest(target)
    except OSError:
        return False


def _atomic_install(source: Path, target: Path, replacements: dict[bytes, bytes]) -> bool:
    try:
        source_info = source.lstat()
    except OSError as error:
        raise HostBootstrapError(f"Bundled host component is unavailable: {source}") from error
    if not stat.S_ISREG(source_info.st_mode) or stat.S_ISLNK(source_info.st_mode):
        raise HostBootstrapError(f"Bundled host component is not a regular file: {source}")
    try:
        data = source.read_bytes()
    except OSError as error:
        raise HostBootstrapError(f"Could not read the bundled runner: {error}") from error
    for marker, value in replacements.items():
        if data.count(marker) != 1:
            raise HostBootstrapError("The bundled runner cannot be bound to this Flatpak installation")
        data = data.replace(marker, value)
    if _is_current(data, target):
        return False

    target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", dir=target.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as output_stream:
            output_stream.write(data)
            output_stream.flush()
            os.fsync(output_stream.fileno())
        temporary.chmod(0o755)
        os.replace(temporary, target)
        directory_fd = os.open(target.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise HostBootstrapError(
            f"Could not install host component {target.name}: {error}"
        ) from error
    return True


def _runner_binding(info_path: Path) -> dict[bytes, bytes]:
    info = ConfigParser(interpolation=None)
    try:
        with info_path.open(encoding="utf-8") as stream:
            info.read_file(stream)
        app_id = info["Application"]["name"]
        instance = info["Instance"]
        arch, branch, commit = (instance[key] for key in ("arch", "branch", "app-commit"))
        app_path = Path(instance.get("original-app-path") or instance["app-path"])
    except (OSError, KeyError, ConfigError, ValueError) as error:
        raise HostBootstrapError("Could not read the running Flatpak installation") from error
    if (
        app_id != APP_ID
        or not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) for value in (arch, branch))
        or not re.fullmatch(r"[0-9a-f]{64}", commit)
        or not app_path.is_absolute()
        or app_path.parts[-6:] != ("app", app_id, arch, branch, commit, "files")
    ):
        raise HostBootstrapError("The active Flatpak has no supported deployment path")
    return {
        b'app_ref=""': f"app_ref={shlex.quote(f'app/{app_id}/{arch}/{branch}')}".encode(),
        b'app_deployment=""': f"app_deployment={shlex.quote(str(app_path.parents[1]))}".encode(),
    }


def bootstrap_flatpak_host_components(
    environment: Mapping[str, str] | None = None,
    *,
    app_prefix: Path = Path("/app"),
    target_home: Path | None = None,
    info_path: Path = Path("/.flatpak-info"),
) -> HostBootstrapResult:
    """Install or refresh the Python-free host-side runner shim."""

    values = os.environ if environment is None else environment
    if str(values.get("FLATPAK_ID", "")).strip() != APP_ID:
        return HostBootstrapResult(False, (), None)
    home = Path(target_home) if target_home is not None else host_home_directory(values)
    target_directory = home / HOST_COMPONENT_DIRECTORY
    name = "game-optimization-run"
    source = Path(app_prefix) / "libexec/game-optimization-run-host"
    updated = _atomic_install(source, target_directory / name, _runner_binding(info_path))
    changed = (name,) if updated else ()
    return HostBootstrapResult(True, changed, target_directory)


__all__ = [
    "HostBootstrapError",
    "HostBootstrapResult",
    "bootstrap_flatpak_host_components",
    "default_runner_path",
    "host_home_directory",
]
