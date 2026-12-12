"""Read session evidence from logs next to a managed OptiScaler installation."""

from collections.abc import Iterable
from datetime import UTC, datetime
import os
from pathlib import Path
import re
import stat
from typing import Any


_LOG_NAME = re.compile(r"OptiScaler(?:_\d+)?\.log", re.IGNORECASE)
_MAX_LOG_BYTES = 8 * 1024 * 1024
# These messages are emitted by the v0.9.5 and v10 loggers. The file logger
# normally truncates on start. A startup banner also bounds concatenated logs.
_SESSION_START = re.compile(r"(?m)^.*\bOptiScaler v[\w.+-]+[^\r\n]*\bloaded\s*$")
_UPSCALER_CHANGED = re.compile(
    r"\bFeatureProvider_(?:Dx11|Dx12|Vk)::ChangeFeature\s+"
    r"init successful for ([^,\r\n]+), upscaler changed"
)
_DLSS_STARTED = re.compile(
    r"\bDLSSFeatureDx12::(?:Init|InitDLSS)\s+_CreateFeature result: NVSDK_NGX_Result_Success\b"
)
# In these implementations, Evaluate reaches the input-resolution log only
# after checking IsInited(). The function entry log alone is insufficient.
_UPSCALER_EVALUATED = re.compile(
    r"\b(XeSSFeature|FFXFeature|FSR31Feature|FSR2Feature)(?:Dx11(?:On12)?|Dx12|Vk(?:On12)?)(?:_212)?"
    r"::Evaluate(?:Internal)?\s+Input Resolution: \d+x\d+",
    re.IGNORECASE,
)
_FG_STARTED = {
    "FSR FG": re.compile(
        r"\b(?:FSRFG_Dx12::Activate\s+D3D12_Configure Enabled: true, result: FFX_API_RETURN_OK \(0\)"
        r"|FSRFG_Vk::\w+\s+Enabled: true, result: The operation was successful\.)"
    ),
    "XeFG": re.compile(
        r"\bXeFG_Dx12::Activate\s+SetEnabled: true,\s+result: XEFG_SWAPCHAIN_RESULT_SUCCESS \(0\)"
    ),
}
_UPSCALER_FALLBACK = re.compile(r"\b(InCmdList [^\r\n]+ is not inited, falling back to FSR 2\.1\.2)\b")
_FG_FALLBACK = re.compile(
    r"\b(Nvngx FG provider [^\r\n]+ is not available, falling back to [^\r\n]+)"
)
_SR_VERSION = re.compile(r"FfxApi (?:Dx12|Vk|Vulkan) SR version: (\d{1,3}\.\d{1,3}\.\d{1,3})")
_NO_FSR4 = re.compile(r"GPU doesn't support FSR 4|can't run any FSR 4 model|disabling FSR 4", re.IGNORECASE)
_UPSCALER_NAMES = {
    "dlss": "DLSS", "xess": "XeSS", "xess_12": "XeSS w/Dx12", "fsr21": "FSR 2.1.2",
    "fsr22": "FSR 2.2.1", "fsr21_12": "FSR 2.1.2 w/Dx12", "fsr22_12": "FSR 2.2.1 w/Dx12",
    "fsr31": "FSR (FidelityFX)", "fsr31_12": "FSR (FidelityFX) w/Dx12",
    "ffx": "FSR (FidelityFX)", "ffx_12": "FSR (FidelityFX) w/Dx12",
    "fsr 3.x": "FSR (FidelityFX)", "fsr 3.x/4": "FSR (FidelityFX)",
    "fsr 3.x w/dx12": "FSR (FidelityFX) w/Dx12", "fsr 3.x/4 w/dx12": "FSR (FidelityFX) w/Dx12",
    "fsr 2.1.2": "FSR 2.1.2", "fsr 2.2.1": "FSR 2.2.1", "fsr 3.1": "FSR 3.1",
    "fsr 2.1.2 w/dx12": "FSR 2.1.2 w/Dx12", "fsr 2.2.1 w/dx12": "FSR 2.2.1 w/Dx12",
    "xess w/dx12": "XeSS w/Dx12", "dlss w/dx12": "DLSS w/Dx12",
}


def latest_runtime_log(directories: Iterable[Path]) -> Path | None:
    """Find the newest standard single-file or per-session log for this install."""
    logs: list[tuple[int, Path]] = []
    for directory in directories:
        try:
            for path in directory.iterdir():
                if _LOG_NAME.fullmatch(path.name):
                    info = path.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode):
                        logs.append((info.st_mtime_ns, path))
        except OSError:
            continue
    latest = max(logs, default=None)
    return latest[1] if latest else None


def inspect_runtime_log(path: Path | None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "logFound": False,
        "status": "not_verified",
        "evidence": [],
        "logPath": str(path) if path is not None else "",
        "logModifiedAt": "",
        "upscaler": "",
        "upscalerFallback": "",
        "frameGeneration": "",
        "frameGenerationFallback": "",
        "stale": False,
    }
    if path is None:
        return result
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                return result
            if info.st_size > _MAX_LOG_BYTES:
                handle.seek(info.st_size - _MAX_LOG_BYTES)
                handle.readline(_MAX_LOG_BYTES)
            text = handle.read(_MAX_LOG_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return result
    result["logFound"] = True
    result["logModifiedAt"] = datetime.fromtimestamp(info.st_mtime, UTC).isoformat()
    start = 0
    for banner in _SESSION_START.finditer(text):
        start = banner.end()
    text = text[start:]

    upscalers: list[tuple[int, str]] = []
    for match in _UPSCALER_CHANGED.finditer(text):
        name = _UPSCALER_NAMES.get(match[1].casefold())
        if name:
            upscalers.append((match.start(), name))
    dlss = max(_DLSS_STARTED.finditer(text), key=re.Match.start, default=None)
    if dlss is not None:
        upscalers.append((dlss.start(), "DLSS"))
    evaluated = max(_UPSCALER_EVALUATED.finditer(text), key=re.Match.start, default=None)
    if evaluated is not None:
        name = {
            "xessfeature": "XeSS",
            "ffxfeature": "FSR (FidelityFX)",
            "fsr31feature": "FSR (FidelityFX)" if "Dx11::" not in evaluated[0] else "FSR 3.1",
            "fsr2feature": "FSR 2.1.2" if "_212::" in evaluated[0] else "FSR 2.2.1",
        }[evaluated[1].casefold()]
        upscalers.append((evaluated.start(), name))
    latest_upscaler = max(upscalers, default=None)
    if latest_upscaler is not None:
        result["upscaler"] = latest_upscaler[1]

    fg_matches = (
        (match.start(), name)
        for name, pattern in _FG_STARTED.items()
        for match in pattern.finditer(text)
    )
    latest_fg = max(fg_matches, default=None)
    if latest_fg is not None:
        result["frameGeneration"] = latest_fg[1]
    for key, pattern in (("upscalerFallback", _UPSCALER_FALLBACK), ("frameGenerationFallback", _FG_FALLBACK)):
        for match in pattern.finditer(text):
            result[key] = match[1].strip()[:300]

    # Keep the older FSR diagnostics as capability hints. A version probe or a
    # failed FSR 4 capability check alone cannot establish an active FSR model.
    evidence: list[str] = []
    versions = _SR_VERSION.findall(text)
    if versions:
        evidence.append(f"FFX SR version {versions[-1]}")
    lite = "Hooked the support check of ffxProvider_FSR4Lite_Int8" in text
    driver = bool(re.search(r"amd(?:vk|xc)ffx64\.dll loaded from", text, re.IGNORECASE))
    if lite:
        evidence.append("ffxProvider_FSR4Lite_Int8 hooked")
    if driver:
        evidence.append("AMD driver FSR library loaded")
    if re.search(r"4\.1\.1-(?:igpu-)?(?:lossy2?-)?cyboman", text, re.IGNORECASE):
        evidence.append("Cyboman upscaler build reported")
    if _NO_FSR4.search(text):
        evidence.append("OptiScaler reported that FSR 4 is unavailable")
    if lite and driver:
        result["status"] = "log_indicates_fsr4_int8_lite"
    elif versions and int(versions[-1].split(".", 1)[0]) >= 4:
        result["status"] = "log_indicates_fsr4"
    result["evidence"] = evidence
    return result
