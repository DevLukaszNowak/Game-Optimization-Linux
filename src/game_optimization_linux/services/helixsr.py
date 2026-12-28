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
import signal
import struct
import subprocess
import tempfile
import threading
from typing import Any, Callable
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
import zipfile
import zlib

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
DX12_DIRECTORY = re.compile(r"(?:^|[_-])(?:dx12|d3d12|directx12)(?:$|[_-])", re.IGNORECASE)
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


# HelixSR 3.4.1 builds these with its native Vulkan compiler. The upstream
# setup treats missing Vulkan kernels as optional, even on a successful exit.
VULKAN_KERNELS = {
    "px_k5n": "k5n.hlsl",
    "px_k5n_w64": "w64_k5n.hlsl",
    "px_u8_w64": "u8_w64.hlsl",
    "px_u8_fp32": "u8_fp32.hlsl",
    "px_u8_w64_fp32": "u8_w64_fp32.hlsl",
    "px_k5nxf": "k5nxf.hlsl",
    "px_k5nx_w64": "w64_k5nx.hlsl",
    "px_k5nxf_w64": "w64_k5nxf.hlsl",
}
VULKAN_MIN_MODULES = 215
_DXC_RECORD = "[gameopti-vulkan-dxc] "


def setup_failure_details(log_text: str, returncode: int) -> dict[str, Any]:
    commands = {}
    failed = {}
    fcgl = set()
    selected = ""
    segv = returncode == -signal.SIGSEGV
    for line in log_text.splitlines():
        if not line.startswith(_DXC_RECORD):
            continue
        try:
            record = json.loads(line[len(_DXC_RECORD):])
            args = record["argv"]
            name = Path(args[args.index("-Fo") + 1]).stem
            code = int(record["exit"])
            commands.setdefault(name, []).append(args)
            selected = record["dxc"]
            if record["fcgl"]:
                fcgl.add(name)
            if code < 0:
                segv |= code == -signal.SIGSEGV
            if code:
                failed[name] = code
            else:
                failed.pop(name, None)
        except (IndexError, KeyError, TypeError, ValueError):
            continue
    fatal = {name: code for name, code in failed.items() if code < 0}
    shaders = sorted(VULKAN_KERNELS.get(name, name) for name in (fatal or (failed if returncode else {})))
    error = ""
    if fatal:
        code = next(iter(fatal.values()))
        error = f"DXC terminated by {signal.strsignal(-code) or f'signal {-code}'}"
    return {
        "stage": "vulkan-shader" if shaders else "setup", "shader": next(iter(shaders), ""),
        "shaders": shaders, "signal": "SIGSEGV" if segv else "", "error": error,
        "dxc": {"selectedDxc": selected, "commands": commands}, "shadersFcgl": sorted(fcgl),
    }


def _pak_entries(data):
    if data[:8] != b"HXSRKPAK" or len(data) < 16:
        raise ValueError("Invalid kernel pack header")
    version, count = struct.unpack_from("<II", data, 8)
    table_end = 16 + 40 * count
    if version != 2 or table_end > len(data):
        raise ValueError("Invalid kernel pack index")
    entries = {}
    for entry in range(16, table_end, 40):
        key, offset, size = struct.unpack_from("<32sII", data, entry)
        name = key.rstrip(b"\0").decode("ascii")
        if not name or name in entries or offset < table_end or offset + size > len(data):
            raise ValueError("Invalid kernel pack entry")
        entries[name] = memoryview(data)[offset:offset + size]
    return entries


def _vulkan_network_pack(root):
    folder = root / "HelixSR"
    external = folder / "helixsr_kernels.pak"
    if external.is_file():
        return external.read_bytes()
    dll = folder / "helixsr.dll"
    if not dll.is_file() or dll.stat().st_size < 32:
        return b""
    with dll.open("rb") as stream:
        footer = stream.seek(-32, os.SEEK_END)
        magic, weights_size, pack_size, version = struct.unpack("<8sQQQ", stream.read(32))
        if magic != b"HXSRNET1":
            return b""
        if version != 1 or not weights_size or not 0 < pack_size <= MAX_UNPACKED or weights_size + pack_size > footer:
            raise ValueError("Invalid embedded HelixSR network footer")
        stream.seek(footer - pack_size)
        return stream.read(pack_size)


def spirv_module_report(root: Path, *, validator: list[str] | None = None,
                        validation_dir: Path | None = None, required=VULKAN_KERNELS,
                        min_count=VULKAN_MIN_MODULES) -> dict[str, Any]:
    """Inspect all packed modules and run spirv-val when a validator is supplied."""
    report = {"count": 0, "missing": sorted(required), "invalid": [], "complete": False,
              "validated": 0}
    try:
        network = _vulkan_network_pack(root)
        if not network:
            return report
        packed = _pak_entries(network).get("hx_vk_pak")
        if packed is None:
            return report
        if packed[:8] != b"HXVKZ1\0\0" or len(packed) < 16:
            raise ValueError("Invalid Vulkan pack header")
        size, = struct.unpack_from("<Q", packed, 8)
        if not 16 <= size <= MAX_UNPACKED:
            raise ValueError("Unexpected Vulkan pack size")
        decoder = zlib.decompressobj(-15)
        unpacked = decoder.decompress(packed[16:], size + 1)
        if not decoder.eof or decoder.unused_data or len(unpacked) != size:
            raise ValueError("Invalid Vulkan pack compression")
        entries = _pak_entries(unpacked)
        modules = {name: blob for name, blob in entries.items()
                   if not ("_split_meta" in name and blob[:4] == b"HXOS")}
        report["count"] = len(modules)
        report["missing"] = sorted(required.keys() - modules.keys())
        for name, blob in modules.items():
            if len(blob) < 20 or len(blob) % 4:
                report["invalid"].append(name)
                continue
            magic, version, _, bound, schema = struct.unpack_from("<5I", blob)
            if magic != 0x07230203 or version not in range(0x00010000, 0x00010600, 0x100) or not bound or schema:
                report["invalid"].append(name)
        if validator:
            report["validator"] = " ".join(validator)
            with tempfile.TemporaryDirectory(prefix="helixsr-spirv-", dir=validation_dir) as temporary:
                path = Path(temporary) / "module.spv"
                for name, blob in modules.items():
                    path.write_bytes(blob)
                    result = subprocess.run([*validator, "--target-env", "vulkan1.2", str(path)],
                                            capture_output=True, text=True, check=False, timeout=30)
                    if result.returncode:
                        if name not in report["invalid"]:
                            report["invalid"].append(name)
                        report.setdefault("validationErrors", {})[name] = (result.stderr or result.stdout).strip()[-500:]
                    else:
                        report["validated"] += 1
        report["complete"] = (len(modules) >= min_count and not report["missing"] and not report["invalid"]
                              and (not validator or report["validated"] == len(modules)))
    except (OSError, ValueError, zlib.error, struct.error, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    return report


def _prepare_vulkan_setup(release):
    # DXC 2609's optimizer crashes on several kernel families. The FP32
    # input kernels below require DXC's normal lowering of storage pointers.
    # Bypass the optimizer from the first attempt for the other Vulkan jobs.
    path = release / "setup/lib/setup_vk_shaders.py"
    if not path.is_file():
        raise HelixSrError("HelixSR 3.4.1 is missing its Vulkan compiler script")
    source = path.read_text(encoding="utf-8")
    marker = "            r = subprocess.run([dxc] + extra + args, capture_output=True, text=True)"
    command = """            import json
            with cond:
                if fatal:
                    return None, fatal[0]
            kernel = name.removesuffix("_fp32").removesuffix("_w64")
            needs_lowering = name.endswith("_fp32") and (
                kernel in {"px_k4", "px_k9"} or kernel.startswith(("px_c8_", "px_k8_", "px_m8_"))
            )
            fcgl = Path(dxc).parent.parent.name == "dxc2609-linux" and not needs_lowering
            command = [dxc] + extra + args + (["-fcgl"] if fcgl else [])
            try:
                r = subprocess.run(command, capture_output=True, text=True)
            except OSError as error:
                stop(f"Cannot run DXC for {spv.name}: {error}")
                return None, str(error)
            print(__GAMEOPTI_PREFIX__ + json.dumps({
                "dxc": str(dxc), "argv": command, "exit": r.returncode, "fcgl": fcgl,
            }), flush=True)
            if r.returncode < 0:
                error = f"DXC terminated by signal {-r.returncode} compiling {spv.name}"
                stop(error)
                return None, error"""
    stop = """    fatal = []

    def stop(error):
        with cond:
            if not fatal:
                fatal.append(error)
            pending.clear()
            cond.notify_all()

"""
    replacements = {
        marker: command.replace("__GAMEOPTI_PREFIX__", repr(_DXC_RECORD)),
        "    def take():": stop + "    def take():",
        "    return blobs, failed": "    if fatal:\n        raise SystemExit(fatal[0])\n    return blobs, failed",
    }
    for old, new in replacements.items():
        if source.count(old) != 1:
            raise HelixSrError("Unexpected HelixSR 3.4.1 Vulkan compiler entry point")
    patched = source
    for old, new in replacements.items():
        patched = patched.replace(old, new)
    path.write_text(patched, encoding="utf-8")
    return path, source


def helixsr_present(directory: Path) -> bool:
    """HelixSR (Scaler or FSR drop-in) is installed in this executable folder."""
    directory = Path(directory)
    if any((directory / marker).exists() for marker in MARKERS):
        return True
    return any(True for _ in directory.glob("amd_fidelityfx*.original.dll"))


def helixsr_way(directory: Path) -> str:
    """"scaler" (the game's DLSS option feeds HelixSR), "fsr" (drop-in) or "" (not installed)."""
    directory = Path(directory)
    if not helixsr_present(directory):
        return ""
    scaler = any((directory / name).exists() for name in ("HelixSR-Scaler.files", "HelixSR-Scaler-backup")) or (
        (directory / "HelixSR/helixsr.dll").exists() and (directory / "OptiScaler.ini").exists())
    return "scaler" if scaler else "fsr"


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
        self.game_bridge_lock = threading.Lock()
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

    def bridge(self, command, *args, target=None, timeout=120, release=None) -> dict[str, Any]:
        release = release or self.release_dir()
        if release is None:
            raise HelixSrError("HelixSR is not downloaded yet")
        python = ["/usr/bin/python3", "-I", "-B"]
        if target is None:
            argv = [*python, str(release / "setup/helixsr_bridge.py"), str(release), command, *map(str, args)]
        else:
            script = Path(__file__).with_name("helixsr_game_bridge.py")
            root, executable = target
            argv = [*python, str(script), str(release), str(root), executable, command, *map(str, args)]
        with self.game_bridge_lock:
            result = self.runner(argv, capture_output=True, text=True, timeout=timeout, check=False)
        try:
            value = json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise HelixSrError(result.stderr.strip()[-400:] or "HelixSR's bridge gave no answer") from None
        if not value.get("ok"):
            raise HelixSrError(str(value.get("error") or "HelixSR's bridge failed"))
        return value

    # --- game context ----------------------------------------------------------------------------
    def _selection_path(self, game) -> Path:
        return self.root / "executables" / (self.optiscaler.game_key(game) + ".txt")

    @staticmethod
    def _executable_score(candidate) -> tuple[int, str]:
        path = Path(candidate.relative_path)
        score = candidate.score
        if any(DX12_DIRECTORY.search(part) for part in path.parts[:-1]):
            score += 24
        if re.search(r"launcher|bootstrap|dedicatedserver", path.stem, re.IGNORECASE):
            score -= 65
        return -score, path.as_posix().casefold()

    def _executable_context(self, game, root: Path):
        resolver = self.optiscaler.executable_resolver
        selection = self._selection_path(game)
        saved = selection.read_text(encoding="utf-8").strip() if selection.is_file() else ""
        hint = saved or getattr(game, "executable_path", "")
        resolution = resolver.resolve(game, hint)
        candidates = sorted((item for item in resolution.candidates if item.wine),
                            key=self._executable_score)
        stored = resolver.validate_selected(game, hint) if hint else None
        if stored and not stored.wine:
            stored = None
        if saved and stored is None:
            return None, candidates, "The saved EXE is unavailable. Choose the game executable again."
        backup_directory = self._state(game).get("directory")
        if not saved and backup_directory:
            previous = next((item for item in candidates
                             if (root / item.relative_path).parent == Path(backup_directory)), None)
            if previous:
                stored = previous
        for candidate in ([stored] if stored else candidates):
            if resolver.validate_selected(game, candidate.relative_path):
                return candidate, candidates, ""
        return None, candidates, "No Windows game executable was found. Browse for the game's EXE."

    def _select_executable(self, game, values):
        path = urlsplit(str(values.get("path") or ""))
        if path.scheme and (path.scheme != "file" or path.netloc not in ("", "localhost")):
            raise HelixSrError("Select a local EXE inside the game directory")
        text = unquote(path.path) if path.scheme else str(values.get("path") or "")
        resolver = self.optiscaler.executable_resolver
        candidate = resolver.validate_selected(game, text)
        if candidate is None or not candidate.wine:
            raise HelixSrError("Select a regular EXE inside the game directory")
        root = self.optiscaler._canonical_game_root(game)
        current, _, _ = self._executable_context(game, root)
        current_dir = (root / current.relative_path).parent if current else None
        backup = self._state(game)
        directory = (root / candidate.relative_path).parent
        if ((backup and Path(backup["directory"]) != directory)
                or (current_dir and current_dir != directory and helixsr_present(current_dir))):
            raise HelixSrError("Remove HelixSR from the current executable folder before changing folders")
        _atomic_write(self._selection_path(game), candidate.relative_path + "\n")
        return {"executable": candidate.relative_path}

    def state_path(self, game) -> Path:
        return self.backups / self.optiscaler.game_key(game) / "state.json"

    def _state(self, game) -> dict[str, Any]:
        try:
            return json.loads(self.state_path(game).read_text())
        except (OSError, ValueError):
            return {}

    def installed_way(self, game) -> str:
        """Which HelixSR method sits in this game, however it was installed; reads only."""
        selected, others = [], []
        recorded = self._state(game).get("directory")
        if recorded:
            others.append(Path(recorded))
        try:
            root = self.optiscaler._canonical_game_root(game)
            candidate, candidates, _ = self._executable_context(game, root)
            if candidate is not None:
                selected.append((root / candidate.relative_path).parent)
                if self._selection_path(game).is_file() or getattr(game, "executable_path", ""):
                    return helixsr_way(selected[0])  # a chosen EXE: other folders do not count
            others.extend((root / item.relative_path).parent for item in candidates)
        except (ValueError, OSError) as error:
            logger.debug("HelixSR detection failed: %s", error)
        # The selected EXE decides; other folders only if it has no HelixSR.
        return next(filter(None, map(helixsr_way, dict.fromkeys([*selected, *others]))), "")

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

    def blockers(self, game, executable, info) -> list[str]:
        with self.game_bridge_lock:
            found = [item for item in self.optiscaler.installation_blockers(game, executable)
                     if not item.startswith("HelixSR is installed")]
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
        result["release"] = self._release_status(release)
        result["backup"] = self._state(game)
        try:
            root = self.optiscaler._canonical_game_root(game)
            candidate, candidates, error = self._executable_context(game, root)
            result.update(gameRootUrl=root.as_uri(), executableCandidates=[item.relative_path for item in candidates])
        except (ValueError, OSError) as error:
            return {**result, "gameError": str(error)}
        if candidate is None:
            return {**result, "gameError": error}
        executable = candidate.relative_path
        directory = (root / executable).parent
        result.update(executable=executable, executableDir=str(directory))
        try:
            games = self.bridge("games", "--folder", root, target=(root, executable)).get("games", [])
        except (HelixSrError, OSError, subprocess.SubprocessError) as error:
            return {**result, "gameError": str(error)}
        info = next((item for item in games if item.get("exe_folder") == str(directory)), None)
        if info is None:
            return {**result, "gameError": "HelixSR could not inspect the selected executable folder"}
        reported = info.get("ways", [])
        network_ready = result["release"].get("network_ready") is True
        hlx_ready = result["release"].get("hlx_ready")
        method_errors = {}
        scaler_package_available = (release / "helixsr-scaler/OptiScaler.dll").is_file()
        if "scaler" in reported:
            if not scaler_package_available:
                method_errors["scaler"] = "The downloaded release is missing HelixSR Scaler."
            elif not network_ready:
                method_errors["scaler"] = "Build the HLX DLSS network before applying HelixSR Scaler."
        if "fsr" in reported:
            if any(not os.access((root / relative).parent, os.W_OK | os.X_OK)
                   for relative in info.get("fsr_targets", [])):
                method_errors["fsr"] = "An FSR file is in a folder GameOpti cannot write to"
            elif hlx_ready is False or hlx_ready is None and not network_ready:
                method_errors["fsr"] = "Build the FSR drop-in before applying it to the game."
        ways = [way for way in reported if way in WAYS and way not in method_errors]
        info = {**info, "ways": ways, "reportedWays": [way for way in reported if way in WAYS],
                "recommended": info.get("recommended") if info.get("recommended") in ways
                else next(iter(ways), next(iter(reported), None))}
        result.update(methodErrors=method_errors, scalerPackageAvailable=scaler_package_available)
        if not reported and not info.get("installed"):
            result["gameError"] = "The selected game has no installation method with this HelixSR setup"
        result.update(game=info, blockers=self.blockers(game, executable, info))
        if info.get("installed"):
            try:
                result["settings"] = self.bridge("settings-get", "--game", root, target=(root, executable))
            except HelixSrError as error:
                result["settingsError"] = str(error)
        return result

    # --- background job --------------------------------------------------------------------------
    def job_status(self) -> dict[str, Any]:
        with self.lock:
            return {**self.job, "logTail": "\n".join(self.log)}

    def start(self, action: str, game, values: dict[str, Any]) -> bool:
        functions = {"download": self._download, "import": self._import, "setup": self._setup, "install": self._install,
                     "select-executable": self._select_executable,
                     "remove": self._remove, "rollback": self._rollback, "frame-generation": self._frame_generation,
                     "settings": self._settings}
        if action not in functions:
            raise HelixSrError(f"Unknown HelixSR action {action}")
        with self.lock:
            if self.job.get("state") == "running":
                return False
            self.job = {"state": "running", "action": action, "error": "", "startedAt": datetime.now(UTC).isoformat()}
            if action == "setup":
                self.job["setupOptions"] = dict(values or {})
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

    def _release_status(self, release, *, validator=None):
        status = self.bridge("status", release=release)
        try:
            vulkan_available = "--vulkan" in (release / "setup/helixsr_setup.py").read_text(encoding="utf-8")
        except OSError:
            vulkan_available = False
        requirements = {} if release.name == "HelixSR-3.4.1" else {"required": {}, "min_count": 1}
        modules = spirv_module_report(release, validator=validator, validation_dir=release.parent,
                                      **requirements) if vulkan_available else {}
        status.update(vulkan_available=vulkan_available,
                      vulkan_ready=bool(status.get("network_ready") and modules.get("complete")),
                      vulkanModules=modules)
        return status

    def _vulkan_validator(self):
        local = shutil.which("spirv-val")
        argv = [local] if local else self._host(["spirv-val"])
        try:
            result = subprocess.run([*argv, "--version"], capture_output=True, timeout=15, check=False)
            if result.returncode == 0:
                return argv
        except (OSError, subprocess.SubprocessError):
            pass
        raise HelixSrError("Vulkan shader validation requires spirv-val (SPIRV-Tools).")

    def _setup(self, _game, values):
        if values.get("consent") is not True:
            raise HelixSrError("Confirm the downloads the HelixSR setup makes first")
        release = self.release_dir()
        if release is None:
            raise HelixSrError("HelixSR is not downloaded yet")
        status = self._release_status(release)
        optional = (("presetK", "k", "--preset-k"), ("vulkan", "vulkan", "--vulkan"),
                    ("buildFg", "fg", None))
        pending = [(flag, cli) for choice, flag, cli in optional
                   if values.get(choice) is True and not status.get(f"{flag}_ready")]
        if any(not status.get(f"{flag}_available") for flag, _ in pending):
            raise HelixSrError("The downloaded release does not support one of the selected build options")
        if status.get("network_ready") and status.get("hlx_ready") is not False and not pending:
            return status
        build_vulkan = ("vulkan", "--vulkan") in pending
        validator = self._vulkan_validator() if build_vulkan else None
        log = self.root / "setup.log"
        with tempfile.TemporaryDirectory(prefix=".helixsr-setup-", dir=release.parent) as temp:
            stage = Path(temp) / release.name
            shutil.copytree(release, stage)
            argv = ["bash", str(stage / "helixsr-setup.sh"), "--yes"]
            argv.extend(cli for _, cli in pending if cli)
            if build_vulkan and status.get("network_ready"):
                argv.append("--rebuild")
            if values.get("buildFg") is False and status.get("fg_available"):
                argv.append("--no-fg")
            trace = None
            if build_vulkan and release.name == "HelixSR-3.4.1":
                trace = _prepare_vulkan_setup(stage)
            self.process = self.popen(self._host(argv), cwd=stage, env=dict(self.environ), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            with open(log, "w", encoding="utf-8") as stream:
                for line in self.process.stdout:
                    stream.write(line)
                    if not line.startswith(_DXC_RECORD):
                        self._say(line.rstrip("\n"))
            code = self.process.wait()
            if self.cancelled.is_set():
                raise HelixSrError("HelixSR setup cancelled")
            if trace:
                path, source = trace
                path.write_text(source, encoding="utf-8")
            failure = setup_failure_details(log.read_text(encoding="utf-8", errors="replace"), code)
            result = self._release_status(stage, validator=validator) if not code else {}
            if build_vulkan and not code and not result.get("vulkan_ready"):
                modules = result["vulkanModules"]
                unavailable = modules.get("missing", []) + modules.get("invalid", [])
                shaders = sorted({VULKAN_KERNELS.get(name, name) for name in unavailable})
                validation_errors = modules.get("validationErrors", {})
                reason = (modules.get("error") or next(iter(validation_errors.values()), "") or
                          f"Vulkan pack is incomplete ({modules['count']} modules)")
                failure.update(stage="vulkan-validation", shaders=shaders, shader=next(iter(shaders), ""), error=reason)
            with self.lock:
                self.job["diagnostics"] = failure
            if (code or not result.get("network_ready") or result.get("hlx_ready") is False
                    or any(not result.get(f"{flag}_ready") for flag, _ in pending)):
                detail = f" ({', '.join(failure['shaders'])})" if failure.get("shaders") else ""
                reason = f": {failure['error']}" if failure.get("error") else ""
                raise HelixSrError(f"HelixSR setup stopped in {failure['stage']}{detail}{reason}; see {log}")
            backup = Path(temp) / "previous"
            release.rename(backup)
            try:
                stage.rename(release)
            except OSError:
                backup.rename(release)
                raise
            return result

    def _game_info(self, game, values):
        return self._checked_game_info(self.status(game), values)

    @staticmethod
    def _checked_game_info(current, values):
        if not current.get("game"):
            raise HelixSrError(current.get("gameError") or "HelixSR does not see this game's executable folder")
        if values.get("executable", current["executable"]) != current["executable"]:
            raise HelixSrError("The game executable changed. Check the selection and try again")
        return current

    def _game_bridge(self, game, current, command, *args, **kwargs):
        root = self.optiscaler._canonical_game_root(game)
        return self.bridge(command, "--game", root, *args, target=(root, current["executable"]), **kwargs)

    def _install(self, game, values):
        current = self._game_info(game, values)
        info, directory = current["game"], Path(current["executableDir"])
        way = values.get("way") or info.get("recommended") or "scaler"
        if way not in WAYS or way not in info.get("ways", []):
            raise HelixSrError(current.get("methodErrors", {}).get(way) or f"This game cannot use the {way} way")
        if current["blockers"]:
            raise HelixSrError(current["blockers"][0])
        if current["backup"] and current["backup"].get("directory") != str(directory):
            raise HelixSrError("The saved backup belongs to a different executable folder")
        if not current["backup"] and not info.get("installed") and not helixsr_present(directory):
            self.protect(game, directory, info.get("fsr_targets", []))
        elif current["backup"] and info.get("installed") == "scaler" and way == "fsr":
            self.protect(game, directory, info.get("fsr_targets", []), include_scaler=False)
        release = self.release_dir()
        args = ["--way", way]
        if way == "scaler":
            args += ["--scaler", release / "helixsr-scaler"]
            fg = values.get("frameGeneration")
            if fg in {"on", "off"}:
                args += ["--fg", fg]
        result = self._game_bridge(game, current, "install", *args, timeout=600)
        for message in result.get("messages", []):
            self._say(message)
        installed = result.get("game", {})
        if installed.get("installed") != way or installed.get("exe_folder") != str(directory):
            raise HelixSrError("HelixSR did not confirm installation for the selected executable")
        return installed

    def _remove(self, game, values):
        root = self.optiscaler._canonical_game_root(game)
        with self.game_bridge_lock:
            if self.optiscaler._process_detector(root):
                raise HelixSrError("The game is currently running")
        current = self.status(game)
        if not current.get("executable") and current.get("backup"):
            directory = Path(current["backup"]["directory"])
            if not directory.is_relative_to(root) or directory.resolve() != directory:
                raise HelixSrError("The saved backup is outside this game directory")
            if helixsr_present(directory) or any(
                helixsr_present((root / item["path"]).parent)
                for item in current["backup"].get("files", []) if item.get("gameRelative")
            ):
                raise HelixSrError("Choose an EXE in the original executable folder before removing HelixSR")
            return self.restore(game, directory)
        current = self._checked_game_info(current, values)
        directory = Path(current["executableDir"])
        if current["backup"] and current["backup"].get("directory") != str(directory):
            raise HelixSrError("The saved backup belongs to a different executable folder")
        if current["game"].get("installed"):
            self._game_bridge(game, current, "remove", timeout=600)
        return self.restore(game, directory)

    def _rollback(self, game, values):
        current = self._game_info(game, values)
        return self._game_bridge(game, current, "rollback", timeout=600).get("game", {})

    def _frame_generation(self, game, values):
        current = self._game_info(game, values)
        on = "true" if values.get("enabled") is True else "false"
        return self._game_bridge(game, current, "scaler-fg", "--on", on).get("game", {})

    def _settings(self, game, values):
        current = self._game_info(game, values)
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
        return self._game_bridge(game, current, "settings-set", "--values", json.dumps(checked))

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
        return sorted(found)

    def protect(self, game, directory: Path, fsr_targets=(), *, include_scaler=True) -> dict[str, Any]:
        """Keep the originals across installs, including FSR DLLs outside the EXE folder."""
        root = self.optiscaler._canonical_game_root(game)
        state_path = self.state_path(game)
        state = self._state(game)
        if state and (state["directory"] != str(directory) or state.get("gameRoot", str(root)) != str(root)):
            raise HelixSrError("The saved backup belongs to a different executable folder")
        entries = list(state.get("files", []))
        saved = {(entry["path"], entry.get("gameRelative", False)) for entry in entries}
        paths = set(self._candidates(directory) if include_scaler else ())
        paths.update(root / relative for relative in fsr_targets)
        for path in sorted(paths):
            if not path.is_relative_to(root) or path.resolve() != path:
                raise HelixSrError(f"HelixSR cannot safely replace {path}")
            if not path.is_file():
                continue
            game_relative = not path.is_relative_to(directory)
            relative = path.relative_to(root if game_relative else directory).as_posix()
            if (relative, game_relative) in saved:
                continue
            copy = state_path.parent / ("game-files" if game_relative else "files") / relative
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
            digest = file_sha256(path)
            if file_sha256(copy) != digest:
                raise HelixSrError(f"Could not keep a verified copy of {relative}")
            entry = {"path": relative, "sha256": digest}
            if game_relative:
                entry["gameRelative"] = True
            entries.append(entry)
        state = {"directory": str(directory), "gameRoot": str(root),
                 "createdAt": state.get("createdAt") or datetime.now(UTC).isoformat(), "files": entries}
        _atomic_write(state_path, json.dumps(state, indent=2) + "\n")
        self._say(f"GameOpti kept copies of {len(entries)} game files")
        return state

    def restore(self, game, directory: Path) -> dict[str, Any]:
        """After HelixSR's own removal: put back any original that is missing; report ones that differ."""
        state = self._state(game)
        if not state:
            return {"restored": [], "differs": []}
        root = self.optiscaler._canonical_game_root(game)
        if (not directory.is_relative_to(root) or directory.resolve() != directory
                or state["directory"] != str(directory) or state.get("gameRoot", str(root)) != str(root)):
            raise HelixSrError("The saved backup belongs to a different executable folder")
        backup = self.state_path(game).parent
        restored, differs = [], []
        for entry in state.get("files", []):
            game_relative = entry.get("gameRelative", False)
            base = root if game_relative else directory
            target = base / entry["path"]
            copy = backup / ("game-files" if game_relative else "files") / entry["path"]
            if (not target.is_relative_to(base) or target.resolve() != target
                    or not copy.is_relative_to(backup) or copy.resolve() != copy):
                raise HelixSrError(f"HelixSR cannot safely restore {target}")
            if not target.exists():
                if file_sha256(copy) != entry["sha256"]:
                    raise HelixSrError(f"The saved copy of {entry['path']} failed its SHA-256 check")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(copy, target)
                restored.append(entry["path"])
            elif file_sha256(target) != entry["sha256"]:
                differs.append(entry["path"])
        if differs:
            self._say("These files differ from GameOpti's copy (a game update?): " + ", ".join(differs) +
                      ". The copy is kept in " + str(backup))
        else:
            shutil.rmtree(self.state_path(game).parent, ignore_errors=True)
        return {"restored": restored, "differs": differs}
