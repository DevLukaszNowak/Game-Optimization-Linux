"""HelixSR per game, through the official release's own JSON bridge (setup/helixsr_bridge.py).

GameOpti downloads the release ZIP from GitHub, checks it against the release's SHA-256 digests, keeps it
unmodified (HelixSR Freeware License), runs the release's setup to build the network on this PC, and calls the
bridge to install, update, configure and remove HelixSR. Before the first install it also keeps its own copy of
every game file HelixSR may replace.
"""
from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import hashlib
import http.client
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import threading
from typing import Any, Callable
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
import zipfile

from .host_bootstrap import host_home_directory
from .optimization_profiles import _atomic_write

logger = logging.getLogger(__name__)

REPOSITORY = "lonewolf0622/HelixSR"
LATEST_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPOSITORY}/releases/download/"
ASSET = re.compile(r"HelixSR-(\d+\.\d+\.\d+)\.zip")
MAX_ZIP = 1 << 30
MAX_UNPACKED = 3 << 30
READ_TIMEOUT = 30  # one stalled read; the transfer then resumes from where it stopped
RETRY_DELAYS = (2, 5, 10, 20, 40, 60)
LICENSE_URL = f"https://github.com/{REPOSITORY}/blob/main/LICENSE"
WAYS = ("scaler", "fsr")
# The bridge's own settings (helixsr_bridge.SETTINGS / SCALER_SETTINGS).
SCALER_SETTINGS = {"HelixSR.WaveSize": ("auto", "64", "32"), "HelixSR.QuickFlow": ("off", "fast", "fastest")}
FSR_SETTINGS = {"Sharpening.Sharpener": ("off", "nvidia", "rcas"), "Sharpening.UseGameSlider": ("true", "false"),
                "Compatibility.WaveSize": ("auto", "default", "64", "32")}
# Files a HelixSR install leaves in the executable folder (bridge HELIX_DIR, SCALER_BACKUP, PREVIOUS, OLD_DLL).
MARKERS = ("HelixSR-fsrfg", "HelixSR-Scaler-backup", "HelixSR-Scaler.files", "HelixSR-previous.zip",
           "HelixSR/helixsr.dll")
SCALER_NAMES = ("dxgi.dll", "winmm.dll", "version.dll", "dbghelp.dll", "d3d12.dll", "wininet.dll", "winhttp.dll")
BACKUP_PATTERNS = ("amd_fidelityfx*.dll", "OptiScaler.ini", "nvngx*.dll", "libxess*.dll", "libxell.dll")


class HelixSrError(ValueError):
    pass


def helixsr_present(directory: Path) -> bool:
    """HelixSR (Scaler or FSR drop-in) is installed in this executable folder."""
    directory = Path(directory)
    if any((directory / marker).exists() for marker in MARKERS):
        return True
    return any(True for _ in directory.glob("amd_fidelityfx*.original.dll"))


def gpu_support(name: str) -> dict[str, Any]:
    """HelixSR's own GPU table (README, 3.4.1). Not a block: HelixSR is untested on most cards."""
    text = name or ""

    def level(value, detail, full=False):
        return {"level": value, "detail": detail, "fsr4Full": full, "gpu": text or "Unknown"}
    if re.search(r"(?i)BC-?250|Cyan Skillfish", text):
        return level("tested", "HelixSR's test GPU: every upscaler is tested.", True)
    if re.search(r"(?i)\bRTX\b", text):
        return level("not_needed", "This card has NVIDIA DLSS. HelixSR is made for cards without it.")
    if re.search(r"(?i)GTX\s*16\d\d", text):
        return level("expected", "Expected to work: HLX DLSS, Preset K and HLX FSR 4 (no HLX FSR 4 Full).")
    if re.search(r"(?i)GTX\s*10\d\d", text):
        return level("expected", "Expected to work on the 32-bit path: HLX DLSS and HLX FSR 4 only.")
    if re.search(r"(?i)\bArc\b", text):
        return level("may_work", "Should work: HLX DLSS, Preset K and HLX FSR 4. Not tested by HelixSR.")
    if re.search(r"(?i)RX\s*5\d{3}|Navi\s*1\d", text):
        return level("expected", "RDNA 1: every upscaler is expected to work. Not tested by HelixSR.", True)
    if re.search(r"(?i)RX\s*6\d{3}|Navi\s*2\d|Van ?Gogh|Steam Deck|Rembrandt|6[0-9]0M\b", text):
        return level("expected", "RDNA 2: every upscaler is expected to work, with 8-bit paths. Not tested by HelixSR.", True)
    if re.search(r"(?i)RX\s*[79]\d{3}|Navi\s*[34]\d|[789][0-9]0M\b", text):
        return level("may_work", "RDNA 3 or newer: may work; HLX FSR 4 Full is expected on RDNA 3. "
                                 "These cards also run AMD's own FSR 4.", True)
    if re.search(r"(?i)Vega|Radeon VII|RX\s*[45]\d\d\b|Polaris", text):
        return level("experimental", "Experimental: HLX DLSS and HLX FSR 4 only.")
    return level("unknown", "HelixSR does not list this GPU.")


def _https(url: str) -> bool:
    return url.startswith("https://")


def file_sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while block := stream.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


class Release:
    def __init__(self, tag, version, url, sha256, size):
        self.tag, self.version, self.url, self.sha256, self.size = tag, version, url, sha256, size


def latest_release(opener=urlopen) -> Release:
    return _release(LATEST_API, opener)


def release_for_tag(tag: str, opener=urlopen) -> Release:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise HelixSrError("Unexpected HelixSR release tag")
    return _release(f"https://api.github.com/repos/{REPOSITORY}/releases/tags/{tag}", opener)


def _release(url, opener) -> Release:
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "GameOpti"})
    with opener(request, timeout=30) as response:
        data = json.loads(response.read(2 << 20))
    tag = str(data.get("tag_name", ""))
    if data.get("draft") or data.get("prerelease"):
        raise HelixSrError("The latest HelixSR release is not a stable release")
    assets = {item.get("name"): item for item in data.get("assets", []) if isinstance(item, dict)}
    match = next((ASSET.fullmatch(name) for name in assets if name and ASSET.fullmatch(name)), None)
    if not match or tag != "v" + match[1]:
        raise HelixSrError("The HelixSR release has no HelixSR-<version>.zip for its tag")
    asset = assets[match[0]]
    url, digest, size = str(asset.get("browser_download_url", "")), str(asset.get("digest", "")), asset.get("size")
    if url != f"{DOWNLOAD_PREFIX}{tag}/{match[0]}" or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise HelixSrError("The HelixSR release asset has an unexpected address or no SHA-256 digest")
    if not isinstance(size, int) or not 0 < size <= MAX_ZIP:
        raise HelixSrError("The HelixSR release asset has an unexpected size")
    sums = assets.get("SHA256SUMS.txt")
    if sums:
        with opener(Request(str(sums["browser_download_url"]), headers={"User-Agent": "GameOpti"}), timeout=30) as response:
            listed = response.read(65536).decode("utf-8", "replace")
        line = re.search(r"(?m)^([0-9a-f]{64})\s+\*?" + re.escape(match[0]) + r"\s*$", listed)
        if not line or line[1] != digest[7:]:
            raise HelixSrError("SHA256SUMS.txt does not match the release asset's digest")
    return Release(tag, match[1], url, digest[7:], size)


def safe_extract(archive: Path, destination: Path) -> Path:
    """Extract unmodified; refuses absolute paths, '..', links and oversized content. Returns the top folder."""
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        tops = {PurePosixPath(item.filename).parts[0] for item in members if item.filename}
        if len(tops) != 1 or sum(item.file_size for item in members) > MAX_UNPACKED:
            raise HelixSrError("The HelixSR archive has an unexpected layout")
        for item in members:
            path = PurePosixPath(item.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in item.filename or (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise HelixSrError(f"Unsafe path in the HelixSR archive: {item.filename}")
        staging = destination.with_name(destination.name + ".partial")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        for item in members:
            bundle.extract(item, staging)
            mode = (item.external_attr >> 16) & 0o777
            if mode & 0o111 and not item.is_dir():
                os.chmod(staging / item.filename, 0o755)
    top = staging / tops.pop()
    for needed in ("setup/helixsr_bridge.py", "helixsr-setup.sh", "helixsr-scaler/OptiScaler.dll", "LICENSE"):
        if not (top / needed).is_file():
            shutil.rmtree(staging, ignore_errors=True)
            raise HelixSrError(f"The HelixSR archive lacks {needed}")
    shutil.rmtree(destination, ignore_errors=True)
    top.rename(destination)
    shutil.rmtree(staging, ignore_errors=True)
    return destination


class HelixSrService:
    def __init__(self, optiscaler, *, dlss_enabler=None, gpu_name: Callable[[], str] = lambda: "",
                 data_root: Path | None = None, backup_root: Path | None = None,
                 environ=None, runner=subprocess.run, popen=subprocess.Popen, opener=urlopen):
        self.optiscaler, self.dlss_enabler, self.gpu_name = optiscaler, dlss_enabler, gpu_name
        self.environ = os.environ if environ is None else environ
        self.root = Path(data_root or host_home_directory(self.environ) / ".local/share/game-optimization-linux/helixsr")
        self.backups = Path(backup_root or self.root / "backups")
        self.runner, self.popen, self.opener = runner, popen, opener
        self.lock = threading.Lock()
        self.job: dict[str, Any] = {"state": "idle"}
        self.cancelled = threading.Event()
        self.log = deque(maxlen=14)
        self.process = None

    # --- host commands -------------------------------------------------------------------------
    def _host(self, argv):
        return (["flatpak-spawn", "--host", *argv] if self.environ.get("FLATPAK_ID") else list(argv))

    def release_dir(self) -> Path | None:
        versions = sorted((path for path in (self.root / "releases").glob("HelixSR-*")
                           if (path / "setup/helixsr_bridge.py").is_file() and ASSET.fullmatch(path.name + ".zip")),
                          key=lambda path: tuple(int(part) for part in path.name.split("-")[1].split(".")))
        return versions[-1] if versions else None

    def bridge(self, command, *args, timeout=120) -> dict[str, Any]:
        release = self.release_dir()
        if release is None:
            raise HelixSrError("HelixSR is not downloaded yet")
        argv = self._host(["/usr/bin/python3", "-B", str(release / "setup/helixsr_bridge.py"), str(release), command,
                           *map(str, args)])
        result = self.runner(argv, capture_output=True, text=True, timeout=timeout, check=False)
        try:
            value = json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise HelixSrError(result.stderr.strip()[-400:] or "HelixSR's bridge gave no answer") from None
        if not value.get("ok"):
            raise HelixSrError(str(value.get("error") or "HelixSR's bridge failed"))
        return value

    # --- game context ----------------------------------------------------------------------------
    def executable_dir(self, game) -> Path:
        service = self.optiscaler
        root = service._canonical_game_root(game)
        profile = service.profile_repository.load(service.game_key(game))
        candidate, _ = service._selected_candidate(game, service.executable_resolver, profile.executable)
        return service._target(root, candidate.relative_path).parent

    def state_path(self, game) -> Path:
        return self.backups / self.optiscaler.game_key(game) / "state.json"

    def _state(self, game) -> dict[str, Any]:
        try:
            return json.loads(self.state_path(game).read_text())
        except (OSError, ValueError):
            return {}

    def conflicts(self, game) -> list[str]:
        found = []
        try:
            optiscaler = self.optiscaler.status(game)
            if optiscaler.get("installed") or optiscaler.get("installationState") in {"installed", "partial", "inconsistent", "corrupt"}:
                found.append("GameOpti's OptiScaler is installed in this game. Remove it on the OptiScaler / FSR tab first.")
        except Exception as error:  # a status failure must not hide the others
            logger.debug("OptiScaler status for HelixSR failed: %s", error)
        if self.dlss_enabler is not None:
            try:
                if self.dlss_enabler.status(game, include_anti_cheat=False).get("active"):
                    found.append("DLSS Enabler is active in this game. Switch it off on the DLSS Enabler tab first.")
            except Exception as error:
                logger.debug("DLSS Enabler status for HelixSR failed: %s", error)
        return found

    def blockers(self, game, info) -> list[str]:
        found = [item for item in self.optiscaler.installation_blockers(game, allow_anticheat_risk=True)
                 if "Anti-cheat" not in item]
        if info.get("anticheat"):
            found.append("Anti-cheat files were found (" + ", ".join(map(str, info["anticheat"])) +
                         "). GameOpti does not install HelixSR into games with anti-cheat.")
        found += self.conflicts(game)
        if info.get("blocked"):
            found.append(str(info["blocked"]))
        return found

    def status(self, game) -> dict[str, Any]:
        release = self.release_dir()
        result: dict[str, Any] = {"success": True, "gpu": gpu_support(self.gpu_name()), "job": self.job_status(),
                                  "downloaded": release is not None, "licenseUrl": LICENSE_URL}
        if release is None:
            return result
        result["release"] = self.bridge("status")
        try:
            directory = self.executable_dir(game)
        except Exception as error:
            return {**result, "gameError": str(error)}
        games = self.bridge("games", "--folder", directory).get("games", [])
        info = next((item for item in games if Path(str(item.get("folder", ""))) == directory
                     or Path(str(item.get("exe_folder", ""))) == directory), {})
        result.update(game=info, executableDir=str(directory), blockers=self.blockers(game, info),
                      backup=self._state(game))
        if info.get("installed"):
            try:
                result["settings"] = self.bridge("settings-get", "--game", directory)
            except HelixSrError as error:
                result["settingsError"] = str(error)
        return result

    # --- background job --------------------------------------------------------------------------
    def job_status(self) -> dict[str, Any]:
        with self.lock:
            return {**self.job, "logTail": "\n".join(self.log)}

    def start(self, action: str, game, values: dict[str, Any]) -> bool:
        functions = {"download": self._download, "import": self._import, "setup": self._setup, "install": self._install,
                     "remove": self._remove, "rollback": self._rollback, "frame-generation": self._frame_generation,
                     "settings": self._settings}
        if action not in functions:
            raise HelixSrError(f"Unknown HelixSR action {action}")
        with self.lock:
            if self.job.get("state") == "running":
                return False
            self.job = {"state": "running", "action": action, "error": "", "startedAt": datetime.now(UTC).isoformat()}
            self.log.clear()
            self.cancelled.clear()

        def run():
            try:
                result = functions[action](game, dict(values or {}))
                with self.lock:
                    self.job.update(state="complete", result=result)
            except Exception as error:  # shown in the panel
                logger.warning("HelixSR %s failed: %s", action, error)
                with self.lock:
                    self.job.update(state="cancelled" if self.cancelled.is_set() else "failed", error=str(error))
            finally:
                self.process = None
        threading.Thread(target=run, name=f"helixsr-{action}", daemon=True).start()
        return True

    def cancel(self) -> bool:
        self.cancelled.set()
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
        return True

    def _say(self, text):
        with self.lock:
            self.log.append(str(text)[-300:])

    def _download(self, _game, values):
        if values.get("acceptLicense") is not True:
            raise HelixSrError("Accept the HelixSR Freeware License first")
        release = latest_release(self.opener)
        target = self.root / "releases" / f"HelixSR-{release.version}"
        if (target / "setup/helixsr_bridge.py").is_file():
            self._say(f"HelixSR {release.version} is already downloaded")
            return {"version": release.version}
        downloads = self.root / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        archive = downloads / f"HelixSR-{release.version}.zip"
        self._say(f"Downloading HelixSR {release.version} ({release.size // 1048576} MiB)")
        self.fetch(release, archive)
        return self._unpack(release, archive, target)

    def _import(self, _game, values):
        """A HelixSR-<version>.zip the user downloaded from the release page; same checks as a download."""
        if values.get("acceptLicense") is not True:
            raise HelixSrError("Accept the HelixSR Freeware License first")
        value = str(values.get("path", ""))
        path = Path(unquote(urlsplit(value).path) if value.startswith("file:") else value)
        match = ASSET.fullmatch(path.name)
        if not match or not path.is_file():
            raise HelixSrError("Choose the official HelixSR-<version>.zip from the HelixSR release page")
        release = release_for_tag("v" + match[1], self.opener)
        if path.stat().st_size != release.size or file_sha256(path) != release.sha256:
            raise HelixSrError("This file is not the official HelixSR release: its SHA-256 does not match")
        self._say(f"SHA-256 matches the official HelixSR {release.version} release")
        return self._unpack(release, path, self.root / "releases" / f"HelixSR-{release.version}", keep=True)

    def _unpack(self, release, archive, target, keep=False):
        self._say("SHA-256 verified; extracting")
        safe_extract(archive, target)
        if not keep:
            archive.unlink(missing_ok=True)
        _atomic_write(self.root / "license-accepted.json", json.dumps(
            {"version": release.version, "acceptedAt": datetime.now(UTC).isoformat()}, indent=2) + "\n")
        return {"version": release.version}

    def fetch(self, release, archive):
        """Resumable download: a stalled or dropped connection is reopened and continues where it stopped."""
        partial = archive.with_name(archive.name + ".part")
        received = partial.stat().st_size if partial.is_file() else 0
        if received > release.size:
            partial.unlink()
            received = 0
        failures = 0
        while received < release.size:
            if self.cancelled.is_set():
                raise HelixSrError("Cancelled")
            headers = {"User-Agent": "GameOpti"}
            if received:
                headers["Range"] = f"bytes={received}-"
            try:
                with self.opener(Request(release.url, headers=headers), timeout=READ_TIMEOUT) as response:
                    if not _https(response.geturl()):
                        raise HelixSrError("The HelixSR download was redirected away from HTTPS")
                    status = getattr(response, "status", 200)
                    if received and status != 206:
                        received = 0  # the server ignored the range: start again
                    with open(partial, "ab" if received else "wb") as stream:
                        while block := response.read(1 << 20):
                            if self.cancelled.is_set():
                                raise HelixSrError("Cancelled")
                            received += len(block)
                            if received > release.size:
                                raise HelixSrError("The HelixSR download is larger than the release says")
                            stream.write(block)
                            failures = 0
                            with self.lock:
                                self.job.update(received=received, total=release.size,
                                                progress=received / release.size)
                if received < release.size:
                    raise ConnectionError("the connection closed early")
            except (OSError, http.client.HTTPException) as error:
                failures += 1
                if failures > len(RETRY_DELAYS):
                    raise HelixSrError(f"The HelixSR download stopped after {len(RETRY_DELAYS)} retries "
                                       f"({received // 1048576} of {release.size // 1048576} MiB kept for the next try): {error}") from error
                delay = RETRY_DELAYS[failures - 1]
                self._say(f"Connection problem ({error}); retrying in {delay} s from {received // 1048576} MiB")
                if self.cancelled.wait(delay):
                    raise HelixSrError("Cancelled") from error
        if file_sha256(partial) != release.sha256:
            partial.unlink(missing_ok=True)
            raise HelixSrError("The HelixSR download failed SHA-256 verification")
        partial.replace(archive)

    def _setup(self, _game, values):
        if values.get("consent") is not True:
            raise HelixSrError("Confirm the downloads the HelixSR setup makes first")
        release = self.release_dir()
        if release is None:
            raise HelixSrError("HelixSR is not downloaded yet")
        argv = ["bash", str(release / "helixsr-setup.sh"), "--yes"]
        argv += ["--preset-k"] if values.get("presetK") is True else []
        argv += ["--vulkan"] if values.get("vulkan") is True else []
        # stdin is closed: the setup's game list ends at once, so it only builds.
        self.process = self.popen(self._host(argv), cwd=release, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1)
        log = self.root / "setup.log"
        with open(log, "w", encoding="utf-8") as stream:
            for line in self.process.stdout:
                stream.write(line)
                self._say(line.rstrip("\n"))
        code = self.process.wait()
        status = self.bridge("status")
        if not status.get("network_ready"):
            raise HelixSrError(f"The HelixSR setup did not build the network (exit status {code}); see {log}")
        return status

    def _game_info(self, game):
        current = self.status(game)
        if not current.get("game"):
            raise HelixSrError(current.get("gameError") or "HelixSR does not see this game's executable folder")
        return current

    def _install(self, game, values):
        current = self._game_info(game)
        info, directory = current["game"], Path(current["executableDir"])
        way = values.get("way") or info.get("recommended") or "scaler"
        if way not in WAYS or way not in info.get("ways", []):
            raise HelixSrError(f"This game cannot use the {way} way")
        if current["blockers"]:
            raise HelixSrError(current["blockers"][0])
        if not info.get("installed") and not helixsr_present(directory):
            self.protect(game, directory)
        release = self.release_dir()
        args = ["--game", directory, "--way", way]
        if way == "scaler":
            args += ["--scaler", release / "helixsr-scaler"]
            if values.get("frameGeneration") in {"on", "off"} and info.get("fg_possible") is not False:
                args += ["--fg", values["frameGeneration"]]
        result = self.bridge("install", *args, timeout=600)
        for message in result.get("messages", []):
            self._say(message)
        return result.get("game", {})

    def _remove(self, game, _values):
        current = self._game_info(game)
        if current["game"].get("installed"):
            if self.optiscaler._process_detector(self.optiscaler._canonical_game_root(game)):
                raise HelixSrError("The game is currently running")
            self.bridge("remove", "--game", current["executableDir"], timeout=600)
        return self.restore(game, Path(current["executableDir"]))

    def _rollback(self, game, _values):
        current = self._game_info(game)
        return self.bridge("rollback", "--game", current["executableDir"], timeout=600).get("game", {})

    def _frame_generation(self, game, values):
        current = self._game_info(game)
        on = "true" if values.get("enabled") is True else "false"
        return self.bridge("scaler-fg", "--game", current["executableDir"], "--on", on).get("game", {})

    def _settings(self, game, values):
        current = self._game_info(game)
        allowed = SCALER_SETTINGS if current["game"].get("installed") == "scaler" else FSR_SETTINGS
        checked = {}
        for key, value in dict(values.get("values") or {}).items():
            if key == "Sharpening.Sharpness" and current["game"].get("installed") == "fsr":
                number = float(value)
                if not 0 <= number <= 1:
                    raise HelixSrError("Sharpness must be between 0 and 1")
                checked[key] = f"{number:g}"
            elif key in allowed and value in allowed[key]:
                checked[key] = value
            else:
                raise HelixSrError(f"Unsupported HelixSR setting {key}={value}")
        return self.bridge("settings-set", "--game", current["executableDir"], "--values", json.dumps(checked))

    # --- GameOpti's own copy of the game's files -------------------------------------------------
    def _candidates(self, directory: Path) -> list[Path]:
        release = self.release_dir()
        names = set(SCALER_NAMES)
        scaler = release / "helixsr-scaler" if release else None
        if scaler and scaler.is_dir():
            names |= {str(path.relative_to(scaler)) for path in scaler.rglob("*") if path.is_file()}
        found = {directory / name for name in names}
        for pattern in BACKUP_PATTERNS:
            found |= set(directory.glob(pattern))
        return sorted(path for path in found if path.is_file() and not path.is_symlink())

    def protect(self, game, directory: Path) -> dict[str, Any]:
        """Copy every existing game file HelixSR may replace, once, before the first install."""
        state_path = self.state_path(game)
        if state_path.exists():
            return self._state(game)
        files_root = state_path.parent / "files"
        shutil.rmtree(files_root, ignore_errors=True)
        entries = []
        for path in self._candidates(directory):
            relative = path.relative_to(directory)
            copy = files_root / relative
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if hashlib.sha256(copy.read_bytes()).hexdigest() != digest:
                raise HelixSrError(f"Could not keep a verified copy of {relative}")
            entries.append({"path": str(relative), "sha256": digest})
        state = {"directory": str(directory), "createdAt": datetime.now(UTC).isoformat(), "files": entries}
        _atomic_write(state_path, json.dumps(state, indent=2) + "\n")
        self._say(f"GameOpti kept copies of {len(entries)} game files")
        return state

    def restore(self, game, directory: Path) -> dict[str, Any]:
        """After HelixSR's own removal: put back any original that is missing; report ones that differ."""
        state = self._state(game)
        if not state:
            return {"restored": [], "differs": []}
        files_root = self.state_path(game).parent / "files"
        restored, differs = [], []
        for entry in state.get("files", []):
            target = directory / entry["path"]
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(files_root / entry["path"], target)
                restored.append(entry["path"])
            elif hashlib.sha256(target.read_bytes()).hexdigest() != entry["sha256"]:
                differs.append(entry["path"])
        if differs:
            self._say("These files differ from GameOpti's copy (a game update?): " + ", ".join(differs) +
                      ". The copy is kept in " + str(files_root))
        else:
            shutil.rmtree(self.state_path(game).parent, ignore_errors=True)
        return {"restored": restored, "differs": differs}
