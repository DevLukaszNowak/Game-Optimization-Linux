import hashlib
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import stat
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import zipfile

from ..config import DATA_DIR
from ..providers.steam import SteamGameProvider
from .texture_remaster import RemasterError


_WOLVENKIT_VERSION = "9.1.1"
_DOTNET_VERSION = "10.0.16"
_WOLVENKIT_URL = (
    "https://github.com/WolvenKit/WolvenKit/releases/download/"
    f"{_WOLVENKIT_VERSION}/WolvenKit.ConsoleLinux-{_WOLVENKIT_VERSION}.zip"
)
_DOTNET_URL = (
    f"https://builds.dotnet.microsoft.com/dotnet/Runtime/{_DOTNET_VERSION}/"
    f"dotnet-runtime-{_DOTNET_VERSION}-linux-x64.tar.gz"
)
_WOLVENKIT_SHA256 = "e6b7bcd109318e6762294bbf859bae31ab907c344815afe007b61a0abb80c2cc"
_DOTNET_SHA512 = (
    "b4cd850a1a2e35254220372ee825feca202df3f51d869c14e7b98ea348ee125c3bbc"
    "4f6fa41270f73041d3a167cac2010f148aa2e3070c7791eeb75ad706265d"
)
_WINDOWS_WOLVENKIT_URL = (
    "https://github.com/WolvenKit/WolvenKit/releases/download/"
    f"{_WOLVENKIT_VERSION}/WolvenKit.Console-{_WOLVENKIT_VERSION}.zip"
)
_WINDOWS_DOTNET_URL = (
    f"https://builds.dotnet.microsoft.com/dotnet/Runtime/{_DOTNET_VERSION}/"
    f"dotnet-runtime-{_DOTNET_VERSION}-win-x64.zip"
)
_WINDOWS_WOLVENKIT_SHA256 = "a14eae46931251635256e7b209cd4aa998ae5039a5fbd506fefaab671bf7f451"
_WINDOWS_DOTNET_SHA512 = (
    "49d59abed15d08c1369a9b8b4441dc472ef95a915d38c0c1090d0b2d6b5fa9e430"
    "cf4e6a410629afeab54dac4b3b0d102ebcdc07ae3930f5954dcf8fe0c30858"
)
_TOOL_NAMES = ("wolvenkit.cli", "WolvenKit.CLI", "cp77tools")
_VERSION_LINE = re.compile(r"(?m)^[ \t]*v?(\d+\.\d+\.\d+(?:[-+][\w.+-]+)?)[ \t]*$")


class WolvenKitError(RemasterError):
    def __init__(self, message, detail=""):
        super().__init__(message)
        self.detail = detail


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise RemasterError("cancelled")


def _setup_root(windows=False):
    suffix = "-windows" if windows else ""
    return DATA_DIR / "tools" / f"wolvenkit-{_WOLVENKIT_VERSION}-dotnet-{_DOTNET_VERSION}{suffix}"


def _host_bridge():
    if os.environ.get("FLATPAK_ID") and shutil.which("flatpak-spawn"):
        return ["flatpak-spawn", "--host", "--watch-bus"]
    return []


def _private_command(directory):
    runtime = directory / "runtime" / "dotnet"
    cli = directory / "console" / "WolvenKit.CLI.dll"
    if runtime.is_file() and cli.is_file():
        return [str(runtime), str(cli)]
    return None


def stop(process):
    """End the runner with everything it started. Wine children would otherwise keep running and hold the pipe."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.stdout.close()
    process.wait()


def _probe(command, cancel, timeout=6):
    _check_cancel(cancel)
    invocation = command + ["--version"]
    with subprocess.Popen(
        invocation,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    ) as process:
        deadline = time.monotonic() + timeout
        try:
            while True:
                _check_cancel(cancel)
                try:
                    output, _ = process.communicate(timeout=max(0.01, min(0.25, deadline - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(invocation, timeout) from None
        except BaseException:
            stop(process)
            raise
    text = output.strip()
    version = _VERSION_LINE.search(text)
    if process.returncode != 0 or version is None:
        raise WolvenKitError(
            "WolvenKit CLI nie zwrócił wersji.",
            f"{shlex.join(invocation)} (kod {process.returncode})\n{text[-8000:]}",
        )
    return version.group(1)


def _find_runnable(commands, cancel, timeout=6):
    errors = []
    for command in commands:
        try:
            return command, _probe(command, cancel, timeout)
        except WolvenKitError as error:
            errors.append(error.detail)
        except (OSError, subprocess.TimeoutExpired) as error:
            errors.append(f"{shlex.join(command)}: {error}")
    raise WolvenKitError(
        "Brak działającego WolvenKit CLI. Użyj przycisku „Skonfiguruj WolvenKit”.",
        "\n\n".join(errors) or "Nie znaleziono pliku wykonywalnego WolvenKit CLI.",
    )


def find_wolvenkit(cancel=None):
    commands = []
    configured = os.environ.get("GAMEOPTI_WOLVENKIT_CLI", "").strip()
    if configured:
        try:
            commands.append(shlex.split(configured))
        except ValueError as error:
            raise WolvenKitError("Nie można odczytać konfiguracji WolvenKit CLI.", str(error)) from error
    bridge = _host_bridge()
    private = _private_command(_setup_root())
    if private:
        commands.append(private)
        if bridge:
            commands.append(bridge + private)
    for name in _TOOL_NAMES:
        executable = shutil.which(name)
        if executable:
            commands.append([executable])
        dotnet_tool = Path.home() / ".dotnet" / "tools" / name
        if dotnet_tool.is_file():
            commands.append([str(dotnet_tool)])
            if bridge:
                commands.append(bridge + [str(dotnet_tool)])
        if bridge:
            commands.append(bridge + [name])
    return _find_runnable(commands, cancel)


def windows_path(path):
    return "Z:" + Path(path).absolute().as_posix().replace("/", "\\")


def _runner_command(executable, environment, bridge, args=()):
    return [
        *bridge, "env", *(f"{name}={value}" for name, value in environment.items()),
        str(executable), *args,
    ]


def _proton_candidates(game_root):
    standard_roots = [root.resolve() for root in SteamGameProvider.standard_roots() if root.is_dir()]
    steam_roots = list(dict.fromkeys(standard_roots))
    for steam_root in steam_roots:
        for candidate in sorted((steam_root / "compatibilitytools.d").glob("*/proton"), reverse=True):
            if candidate.is_file():
                yield steam_root, candidate
    for steam_root in steam_roots:
        library_paths = [steam_root / "steamapps"]
        if game_root:
            library_paths.extend(parent for parent in Path(game_root).resolve().parents if parent.name == "steamapps")
        for library in dict.fromkeys(library_paths):
            for candidate in sorted((library / "common").glob("Proton*/proton"), reverse=True):
                if candidate.is_file():
                    yield steam_root, candidate


def _windows_runners(game_root):
    bridge = _host_bridge()
    prefix_root = DATA_DIR / "tools" / "wolvenkit-compat"
    environment = {"WINEDEBUG": "-all", "WINEDLLOVERRIDES": "mshtml="}
    for name in ("wine", "wine64"):
        wine_env = {**environment, "WINEPREFIX": str(prefix_root / "wine")}
        executable = shutil.which(name)
        if executable:
            yield _runner_command(executable, wine_env, []), True
        if bridge:
            yield _runner_command(name, wine_env, bridge), True
    for steam_root, proton in _proton_candidates(game_root):
        prefix = prefix_root / f"proton-{hashlib.sha256(os.fsencode(proton)).hexdigest()[:12]}"
        proton_env = {
            **environment,
            "STEAM_COMPAT_DATA_PATH": str(prefix),
            "STEAM_COMPAT_CLIENT_INSTALL_PATH": str(steam_root),
            "SteamAppId": "0",
            "SteamGameId": "0",
        }
        for execution in (bridge, []) if bridge else ([],):
            yield _runner_command(proton, proton_env, execution, ("run",)), False


def _windows_commands(directory, game_root, cancel=None, check_runner=False):
    runtime = directory / "runtime" / "dotnet.exe"
    cli = directory / "console" / "WolvenKit.CLI.dll"
    for runner, wine in _windows_runners(game_root):
        _check_cancel(cancel)
        if check_runner and wine:
            try:
                status = subprocess.run(
                    runner + ["--version"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=6,
                    check=False,
                )
                if status.returncode != 0:
                    continue
            except (OSError, subprocess.TimeoutExpired):
                continue
        for argument in runner:
            if argument.startswith(("WINEPREFIX=", "STEAM_COMPAT_DATA_PATH=")):
                Path(argument.partition("=")[2]).mkdir(parents=True, exist_ok=True)
        yield runner + [str(runtime), windows_path(cli)]


def windows_configured(game_root):
    root = _setup_root(windows=True)
    return (
        (root / "runtime" / "dotnet.exe").is_file()
        and (root / "console" / "WolvenKit.CLI.dll").is_file()
        and next(_windows_runners(game_root), None) is not None
    )


def find_texture_wolvenkit(game_root, cancel=None):
    if windows_configured(game_root):
        commands = _windows_commands(_setup_root(windows=True), game_root, cancel)
        command, version = _find_runnable(commands, cancel, timeout=50)
        return command, version, True
    command, version = find_wolvenkit(cancel)
    return command, version, False


def _download(url, destination, expected_bytes, expected_digest, algorithm, cancel, progress):
    for attempt in range(2):
        try:
            _download_once(url, destination, expected_bytes, expected_digest, algorithm, cancel, progress)
            return
        except (URLError, TimeoutError):
            if attempt == 1:
                raise


def _download_once(url, destination, expected_bytes, expected_digest, algorithm, cancel, progress):
    _check_cancel(cancel)
    digest = hashlib.new(algorithm)
    received = 0
    request = Request(url, headers={"User-Agent": "GameOpti-Desktop"})
    with urlopen(request, timeout=20) as response, destination.open("wb") as output:
        origin = urlparse(response.geturl())
        if origin.scheme != "https" or origin.hostname not in {
            "github.com", "release-assets.githubusercontent.com", "builds.dotnet.microsoft.com",
        }:
            raise WolvenKitError("Odrzucono adres pobierania WolvenKit.", response.geturl())
        while chunk := response.read(256 * 1024):
            _check_cancel(cancel)
            received += len(chunk)
            if received > expected_bytes:
                raise WolvenKitError("Pobrany plik WolvenKit ma nieprawidłowy rozmiar.", url)
            output.write(chunk)
            digest.update(chunk)
            progress(received / expected_bytes)
    if received != expected_bytes or digest.hexdigest() != expected_digest:
        raise WolvenKitError("Nie udało się potwierdzić integralności pobranego pliku.", url)


def _unpack_zip(archive, directory, cancel):
    directory.mkdir()
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            _check_cancel(cancel)
            target = directory / member.filename
            kind = stat.S_IFMT(member.external_attr >> 16)
            relative = Path(member.filename)
            if (
                relative.is_absolute() or ".." in relative.parts or "\\" in member.filename
                or not target.resolve().is_relative_to(directory)
                or kind not in {0, stat.S_IFREG, stat.S_IFDIR}
            ):
                raise WolvenKitError("Paczka WolvenKit zawiera niedozwolony wpis.", member.filename)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(member) as content, target.open("xb") as output:
                    shutil.copyfileobj(content, output)


def _unpack_runtime(runtime_archive, directory, cancel):
    directory.mkdir()
    with tarfile.open(runtime_archive, mode="r:gz") as source:
        for member in source:
            _check_cancel(cancel)
            if not (member.isfile() or member.isdir()):
                raise WolvenKitError("Paczka .NET zawiera niedozwolony wpis.", member.name)
            source.extract(member, directory, filter="data")


def _configure(cancel, progress, game_root, windows):
    last_update = None

    def update(message, percent):
        nonlocal last_update
        if progress is not None and (message, percent) != last_update:
            last_update = message, percent
            progress(message, percent)

    _check_cancel(cancel)
    if platform.machine() not in {"x86_64", "amd64"}:
        raise WolvenKitError("Automatyczna konfiguracja WolvenKit wymaga Linuksa x86-64.")
    root = _setup_root(windows)
    bridge = _host_bridge()
    private = _private_command(root)
    if private:
        return _find_runnable([private, bridge + private] if bridge else [private], cancel)
    try:
        if windows and windows_configured(game_root):
            return _find_runnable(_windows_commands(root, game_root, cancel), cancel, timeout=50)
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="wolvenkit-", dir=root.parent) as staging:
            staging = Path(staging)
            archive = staging / "console.zip"
            runtime = staging / ("runtime.zip" if windows else "runtime.tar.gz")
            installation = staging / "installation"
            installation.mkdir()
            if windows:
                commands = list(_windows_commands(installation, game_root, cancel, check_runner=True))
                if not commands:
                    raise WolvenKitError("Konwersja tekstur wymaga Wine lub Proton zainstalowanego w Steam.")
                console_info = (_WINDOWS_WOLVENKIT_URL, 45_266_480, _WINDOWS_WOLVENKIT_SHA256)
                runtime_info = (_WINDOWS_DOTNET_URL, 36_983_775, _WINDOWS_DOTNET_SHA512)
            else:
                console_info = (_WOLVENKIT_URL, 35_997_026, _WOLVENKIT_SHA256)
                runtime_info = (_DOTNET_URL, 36_689_690, _DOTNET_SHA512)
            console_url, console_size, console_digest = console_info
            runtime_url, runtime_size, runtime_digest = runtime_info
            update("Pobieranie WolvenKit CLI…", 0)
            _download(
                console_url, archive, console_size, console_digest, "sha256", cancel,
                lambda fraction: update("Pobieranie WolvenKit CLI…", int(fraction * 35)),
            )
            update("Pobieranie środowiska .NET…", 35)
            _download(
                runtime_url, runtime, runtime_size, runtime_digest, "sha512", cancel,
                lambda fraction: update("Pobieranie środowiska .NET…", 35 + int(fraction * 35)),
            )
            update("Rozpakowywanie narzędzia…", 70)
            _unpack_zip(archive, installation / "console", cancel)
            if windows:
                _unpack_zip(runtime, installation / "runtime", cancel)
            else:
                _unpack_runtime(runtime, installation / "runtime", cancel)
            update("Sprawdzanie wersji WolvenKit CLI…", 90)
            if windows:
                started, version = _find_runnable(commands, cancel, timeout=90)
                installed = started[:-2] + [
                    str(root / "runtime" / "dotnet.exe"), windows_path(root / "console" / "WolvenKit.CLI.dll"),
                ]
            else:
                command = _private_command(installation)
                if command is None:
                    raise WolvenKitError("W pobranej paczce brakuje WolvenKit CLI.")
                started, version = _find_runnable([command, bridge + command] if bridge else [command], cancel)
                installed = started[:-2] + [
                    str(root / "runtime" / "dotnet"), str(root / "console" / "WolvenKit.CLI.dll"),
                ]
            if version != _WOLVENKIT_VERSION:
                raise WolvenKitError("WolvenKit CLI zwrócił inną wersję niż oczekiwana.", version)
            _check_cancel(cancel)
            installation.rename(root)
            return installed, version
    except (OSError, URLError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise WolvenKitError("Nie udało się pobrać lub zainstalować WolvenKit CLI.", str(error)) from error


def configure_wolvenkit(cancel=None, progress=None):
    return _configure(cancel, progress, None, False)


def configure_windows_wolvenkit(cancel=None, progress=None, game_root=None):
    return _configure(cancel, progress, game_root, True)
