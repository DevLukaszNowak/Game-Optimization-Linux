"""Optional Desktop scope for Aqueous's rules.toml / -c contract.

Contract reference: Seafoam-Labs/Aqueous 9e8baae, docs/rules.md and
compositor/aqueous/main.zig. No installation, session replacement or IPC guesses.
GameOpti owns a separate rules file; manual compositor configuration is untouched.
"""
from __future__ import annotations

from dataclasses import replace
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib

if __package__:
    from ..config import GAMES_CONFIG_DIR
    from ..models import validate_game_key
    from .optimization_profiles import _atomic_write
else:  # reviewed, standalone stdlib-only host bridge
    GAMES_CONFIG_DIR = Path.home() / ".config/game-optimization-linux/games"

    def validate_game_key(value):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.%+-]{1,200}", value) or value in {".", ".."}:
            raise ValueError("Invalid game key")
        return value

    def _atomic_write(path, text):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)

SYSTEM_EXECUTABLE = Path("/usr/bin/aqueous")
GAMEOPTI_PATCH_SHA256 = "4c382ad3e29dd1a47a11d84f3ca865904510d0ce8f8fefe02fac7e3cca1b03f0"
WINDOW_PATCH_MARKER = b"GameOpti nested fullscreen output:"
# First entry is Aqueous's own default.
LAUNCH_CHOICES = {"xwaylandScaling": ("legacy", "native"), "gpuPolicy": ("follow", "inherit"),
                  "renderGpu": ("auto", "integrated", "discrete"), "presentation": ("auto", "direct", "copy")}
LAUNCH_ENVIRONMENT = {"gpuPolicy": "AQUEOUS_GPU_POLICY", "renderGpu": "AQUEOUS_RENDER_GPU_PREFERENCE",
                      "presentation": "AQUEOUS_VULKAN_PRESENTATION"}
INSTALL_URL = "https://github.com/Seafoam-Labs/Aqueous#installation"
SCOPES = {"none", "gamescope", "aqueous"}
_STDERR_TAIL_BYTES = 4096
_DIAGNOSTIC_ENVIRONMENT = (
    "WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "XDG_CONFIG_HOME",
    "AQUEOUS_NESTED", "AQUEOUS_MOD", "AQUEOUS_CONFIG", "AQUEOUS_LAYOUT", "AQUEOUS_INPUT",
    "AQUEOUS_RULES", "AQUEOUS_OUTPUTS",
    "AQUEOUS_GAMEOPTI_FULLSCREEN", "AQUEOUS_GAMEOPTI_CAPTURE", "AQUEOUS_GAMEOPTI_HOST_OUTPUT",
    "AQUEOUS_DRM_COLOR_PIPELINE", *LAUNCH_ENVIRONMENT.values(),
    "WLR_BACKENDS", "WLR_RENDERER", "WLR_RENDERER_ALLOW_SOFTWARE", "WLR_RENDER_DRM_DEVICE",
    "WLR_DRM_DEVICES", "WLR_DRM_NO_MODIFIERS", "DRI_PRIME", "LIBGL_ALWAYS_SOFTWARE",
    "MESA_LOADER_DRIVER_OVERRIDE", "MESA_VK_DEVICE_SELECT", "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE",
    "VK_DRIVER_FILES", "VK_ICD_FILENAMES", "VK_ADD_DRIVER_FILES", "AMD_VULKAN_ICD",
    "__NV_PRIME_RENDER_OFFLOAD", "__VK_LAYER_NV_optimus", "__GLX_VENDOR_LIBRARY_NAME",
    "LD_PRELOAD", "LD_LIBRARY_PATH",
    "ENABLE_VK_LAYER_VALVE_steam_overlay_1", "DISABLE_VK_LAYER_VALVE_steam_overlay_1",
)
_GRAPHICS_LIBRARY = re.compile(
    r"(?:lib(?:wlroots|vulkan|drm|gbm|wayland|EGL|GLX|nvidia|gallium)[\w.-]*\.so(?:\.[\w.-]+)?|[\w.-]+_dri\.so)"
)
_RENDER_NODE = re.compile(rb"/dev/dri/renderD[0-9]{1,6}\b")
_PRESENTATION_FAILURE = re.compile(
    rb"output ((?:WL|X11)-[0-9]{1,6}): presentation initialization failed: "
    rb"(PresentationCopyUnavailable|PresentationInitializationFailed|DirectPresentationUnavailable|InvalidPresentationMode)\b"
)
_lock = threading.RLock()
_process = None
_temporary = None


def private_bin() -> Path:
    """Where GameOpti installs a source build (aqueous_install_host.install_root)."""
    if __package__:
        from .host_bootstrap import host_home_directory
        home = host_home_directory(os.environ)
    else:
        home = Path.home()
    return home / ".local/share/game-optimization-linux/aqueous/1.4.1/bin"


def private_root() -> Path:
    return private_bin().parents[1]


def selection_path() -> Path:
    return private_root() / "selected.json"


def _read_selection() -> str:
    try:
        value = json.loads(selection_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(value.get("id", "")) if isinstance(value, dict) else ""


def _usable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _version_probe(path: Path) -> str:
    try:
        result = subprocess.run([str(path), "-version"], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    text = (result.stdout or result.stderr).strip().split()
    if result.returncode == 0 and len(text) > 1 and text[0] == "aqueous" and _version_tuple(text[1]):
        return text[1]
    return ""


def has_window_patch(prefix: Path) -> bool:
    try:
        return WINDOW_PATCH_MARKER in (prefix / "lib/aqueous/libwlroots-0.20.so").read_bytes()
    except OSError:
        return False


def _binary_info(identifier: str, path: Path, source: str) -> dict:
    version = _version_probe(path)
    prefix = path.resolve().parents[1]
    try:
        manifest = json.loads((prefix / "installed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    patched = (isinstance(manifest, dict) and manifest.get("gameoptiPatchSha256") == GAMEOPTI_PATCH_SHA256
               and has_window_patch(prefix))
    return {"id": identifier, "path": str(path), "version": version, "source": source,
            "variant": "patch GameOpti" if patched else "upstream", "patchApplied": patched,
            "available": bool(version)}


def available_versions() -> list[dict]:
    selected = _read_selection()
    root = private_root()
    values = []
    if root.is_dir():
        for directory in sorted(root.iterdir()):
            binary = directory / "bin/aqueous"
            if re.fullmatch(r"\d+\.\d+\.\d+", directory.name) and _usable(binary):
                values.append(_binary_info(f"private:{directory.name}", binary, "GameOpti"))
    for candidate in (shutil.which("aqueous"), SYSTEM_EXECUTABLE):
        if candidate and _usable(Path(candidate)):
            binary = Path(candidate)
            if all(Path(item["path"]).resolve() != binary.resolve() for item in values):
                values.append(_binary_info("system", binary, "system"))
                break
    values.sort(key=lambda item: (_version_tuple(item["version"]), item["patchApplied"], item["id"]), reverse=True)
    choice = next((item for item in values if item["id"] == selected and item["available"]), None)
    if choice is None:
        choice = next((item for item in values if item["available"]), values[0] if values else None)
    for item in values:
        item["selected"] = item is choice
    return values


def selected_info() -> dict:
    if __package__ and os.environ.get("FLATPAK_ID"):
        from . import aqueous_install
        try:
            return aqueous_install.versions()["selected"]
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            return {}
    return next((item for item in available_versions() if item["selected"]), {})


def select_version(identifier: str) -> dict:
    selected = next((item for item in available_versions() if item["id"] == identifier and item["available"]), None)
    if selected is None:
        raise ValueError(f"Aqueous version is unavailable: {identifier}")
    _atomic_write(selection_path(), json.dumps({"id": identifier}) + "\n")
    return {**selected, "selected": True}


def executable() -> str:
    return selected_info().get("path", "")


def control_executable(binary=None) -> str:
    binary = executable() if binary is None else binary
    if binary:
        sibling = Path(binary).with_name("aqueousctl")
        if _usable(sibling):
            return str(sibling)
    return shutil.which("aqueousctl") or ""


def is_available() -> bool:
    return bool(selected_info().get("available"))


def runner_supported() -> bool:
    return not (getattr(sys, "frozen", False) or "__compiled__" in globals())


def supports_game(game) -> bool:
    from ..models import Launcher
    from .steam_launch import uses_flatpak_steam

    return (game is not None and game.launcher is Launcher.STEAM
            and game.launcher_variant != "flatpak" and not uses_flatpak_steam(game))


def host_bridge_path():
    from .host_bootstrap import host_home_directory
    return host_home_directory(os.environ) / ".local/share/game-optimization-linux/bin/aqueous-host.py"


def ensure_host_bridge():
    target = host_bridge_path()
    if target.is_symlink():
        raise ValueError("Aqueous host bridge must not be a symlink")
    source = Path(__file__).read_text()
    if not target.exists() or target.read_text() != source:
        _atomic_write(target, source)
    return target


def window_observation(app_id, *, environment=None, control=None, version=None):
    """Read upstream window-info JSON, without guessing a window-to-PID mapping."""
    unavailable = {"available": False, "focused": None, "pidCorrelation": "unavailable", "observedAt": time.time()}
    try:
        control = control_executable() if control is None else control
        if not control:
            return unavailable
        result = subprocess.run([control, "windows", "--json"], capture_output=True,
                                text=True, timeout=2, check=False, env=environment)
        if result.returncode:
            return unavailable
        windows = json.loads(result.stdout)
        if not isinstance(windows, list):
            return unavailable
        matched = [window for window in windows if isinstance(window, dict) and
                   app_id in (window.get("app_id"), window.get("class"))]
        focused = any("focused" in window.get("states", []) for window in matched) if matched else None
        caps = capabilities(version)
        return {**unavailable, "available": True, "focused": focused, "matcher": app_id,
                "capabilities": caps,
                "pointerCapture": {"protocol": bool(caps.get("pointerConstraints")),
                                    "relativePointer": bool(caps.get("relativePointer")),
                                    "forced": False, "releaseOnFocusLoss": True,
                                    "status": "requested-by-game"},
                "windows": [{key: window.get(key) for key in
                    ("id", "app_id", "class", "output", "workspace", "layout", "geometry", "states")} for window in matched]}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return unavailable


def get_version() -> str:
    return selected_info().get("version", "")


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(value or ""))
    return tuple(int(part or 0) for part in match.groups()) if match else ()


def capabilities(version: str | None = None) -> dict[str, object]:
    """Report version-gated upstream features without claiming outer-window control."""
    version = get_version() if version is None else str(version)
    parsed = _version_tuple(version)
    known = bool(parsed)
    return {"version": version, "versionKnown": known,
            "windowFullscreenRule": known and parsed >= (1, 2, 1),
            "pointerConstraints": known and parsed >= (1, 2, 1),
            "relativePointer": known and parsed >= (1, 2, 1),
            "forcedCursorCapture": False, "outerFullscreen": False,
            "outputInspection": known and parsed >= (1, 3, 0),
            "outputAdaptiveSync": known and parsed >= (1, 3, 0),
            "windowStateControl": known and parsed >= (1, 3, 0)}


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _refresh_hz(value: dict) -> float | None:
    for key in ("refresh", "refresh_rate", "hz"):
        candidate = _number(value.get(key))
        if candidate is not None:
            return float(candidate)
    candidate = _number(value.get("refresh_mhz"))
    return candidate / 1000 if candidate is not None else None


def _mode_details(value):
    if isinstance(value, str):
        match = re.match(r"^(\d+)x(\d+)(?:@([0-9]+(?:\.[0-9]+)?))?", value)
        if match:
            return int(match[1]), int(match[2]), float(match[3]) if match[3] else None
    if isinstance(value, dict):
        return (int(value["width"]) if isinstance(value.get("width"), (int, float)) else None,
                int(value["height"]) if isinstance(value.get("height"), (int, float)) else None,
                _refresh_hz(value))
    return None, None, None


def normalize_output(value: dict) -> dict:
    current = value.get("current_mode", value.get("current", value.get("mode")))
    width, height, refresh = _mode_details(current)
    width = width if width is not None else int(value["width"]) if isinstance(value.get("width"), (int, float)) else None
    height = height if height is not None else int(value["height"]) if isinstance(value.get("height"), (int, float)) else None
    refresh = refresh if refresh is not None else _refresh_hz(value)
    modes = []
    for mode in value.get("modes", ()) if isinstance(value.get("modes", ()), list) else ():
        mode_width, mode_height, mode_refresh = _mode_details(mode)
        if mode_width and mode_height:
            modes.append({"width": mode_width, "height": mode_height, "refresh": mode_refresh})
    name = value.get("name", value.get("connector", value.get("output", "")))
    adaptive = value.get("adaptive_sync", value.get("adaptiveSync", value.get("vrr", None)))
    adaptive_state = "unknown" if adaptive is None else (str(adaptive).casefold() in {"on", "enabled", "true", "yes", "active"}
                    if isinstance(adaptive, str) else bool(adaptive))
    return {"name": str(name), "description": str(value.get("description", value.get("model", "")) or ""),
            "make": str(value.get("make", value.get("manufacturer", "")) or ""),
            "model": str(value.get("model", "") or ""), "serial": str(value.get("serial", "") or ""),
            "edid": str(value.get("edid_sha256", value.get("edid", "")) or ""),
            "enabled": bool(value.get("enabled", value.get("active", True))),
            "width": width, "height": height, "refresh": refresh,
            "adaptiveSync": adaptive_state, "position": value.get("position") if isinstance(value.get("position"), list) else None,
            "scale": _number(value.get("scale")), "modes": modes}


def parse_outputs(payload) -> list[dict]:
    if isinstance(payload, dict):
        payload = payload.get("outputs", payload.get("items"))
    if not isinstance(payload, list):
        raise ValueError("aqueousctl outputs returned an invalid JSON document")
    return [normalized for item in payload if isinstance(item, dict)
            for normalized in [normalize_output(item)] if normalized["name"]]


def query_outputs(*, environment=None, timeout=3, control=None) -> dict:
    binary = control_executable() if control is None else control
    if not binary:
        return {"available": False, "outputs": [], "error": "aqueousctl is not installed"}
    try:
        result = subprocess.run([binary, "outputs", "--json"], capture_output=True, text=True, timeout=timeout,
                                check=False, env=dict(os.environ if environment is None else environment))
        if result.returncode:
            return {"available": False, "outputs": [], "error": (result.stderr or "").strip() or f"aqueousctl exited with status {result.returncode}"}
        return {"available": True, "outputs": parse_outputs(json.loads(result.stdout)), "error": ""}
    except (OSError, ValueError, TypeError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        return {"available": False, "outputs": [], "error": str(error)}


def output_scope_settings(settings: dict, output: dict | None) -> dict:
    value = dict(settings)
    if output:
        value.setdefault("output", output["name"])
        if not value.get("resolution") and output.get("width") and output.get("height"):
            value["resolution"] = f'{output["width"]}x{output["height"]}'
        if not value.get("refresh") and output.get("refresh"):
            value["refresh"] = output["refresh"]
    return value


def select_output(outputs: list[dict], selector: str) -> dict | None:
    selector = str(selector or "").strip()
    if not selector:
        return None
    matches = [item for item in outputs if item.get("name") == selector or item.get("edid") == selector]
    if len(matches) > 1:
        raise ValueError(f"Aqueous output selector is ambiguous: {selector}")
    if not matches:
        raise ValueError(f"Aqueous output is unavailable: {selector}")
    return matches[0]


def _identifier(app_id: str) -> str:
    if not isinstance(app_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", app_id) or ".." in app_id:
        raise ValueError("Invalid Aqueous application matcher")
    return app_id


def _settings(settings: dict) -> dict:
    layout = settings.get("layout", "game")
    if layout not in {"game", "floating"}:
        raise ValueError("Aqueous layout must be game or floating")
    for key, default in (("fullscreen", True), ("vrr", False), ("hdr", False)):
        if type(settings.get(key, default)) is not bool:
            raise ValueError(f"{key} must be boolean")
    if settings.get("vrr") or settings.get("hdr"):
        raise ValueError("HDR and VRR need Aqueous on the display itself; the nested window is SDR")
    value = {"layout": layout, "fullscreen": settings.get("fullscreen", True)}
    for key, default in (("keepRender", False), ("xwayland", True), ("disableEffects", False),
                         ("outerFullscreen", True), ("capturePointer", True)):
        if type(settings.get(key, default)) is not bool:
            raise ValueError(f"{key} must be boolean")
        value[key] = settings.get(key, default)
    blur = False if value["disableEffects"] else settings.get("blur", True)
    if type(blur) is not bool:
        raise ValueError("blur must be boolean")
    opacity = settings.get("opacity", 1.0)
    if isinstance(opacity, bool) or not isinstance(opacity, (int, float)) or not 0 <= opacity <= 1:
        raise ValueError("opacity must be between 0 and 1")
    value.update(blur=blur, opacity=float(opacity))
    adaptive = settings.get("adaptiveSync", False)
    if type(adaptive) is not bool:
        raise ValueError("adaptiveSync must be boolean")
    # A nested Aqueous window cannot apply host KWin VRR. Preserve the request
    # for diagnostics while keeping it out of the upstream rules file.
    value["adaptiveSync"] = adaptive
    for key, allowed in LAUNCH_CHOICES.items():
        choice = settings.get(key, allowed[0])
        if choice not in allowed:
            raise ValueError(f"Invalid Aqueous {key}")
        value[key] = choice
    resolution = settings.get("resolution", "")
    if not isinstance(resolution, str) or not (resolution == "" or re.fullmatch(r"[1-9][0-9]{1,4}x[1-9][0-9]{1,4}", resolution)):
        raise ValueError("Resolution must be empty or WxH")
    refresh = settings.get("refresh", 0)
    if type(refresh) not in (int, float) or not (refresh == 0 or (resolution and 1 <= refresh <= 1000)):
        raise ValueError("Refresh rate needs a resolution and must be 1-1000 Hz")
    scale = settings.get("outputScale", 0)
    if type(scale) not in (int, float) or not (scale == 0 or 0.5 <= scale <= 3.0):
        raise ValueError("Output scale must be 0.5-3.0")
    value.update(resolution=resolution, refresh=refresh, outputScale=scale)
    enums = {"anchor": {"center", "top", "bottom", "left", "right"},
             "buffer_scale_policy": {"native", "integer-ceil"}}
    if settings.get("scaleFilter", ""):
        enums["scaleFilter"] = {"auto", "bilinear", "nearest", "high-quality"}
    for key, allowed in enums.items():
        if key in settings:
            if settings[key] not in allowed:
                raise ValueError(f"Invalid Aqueous {key}")
            value[key] = settings[key]
    if settings.get("output", ""):
        output = settings["output"]
        if not isinstance(output, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", output):
            raise ValueError("Invalid output connector")
        value["output"] = output
    for key in ("hostOutput", "displayId"):
        connector = settings.get(key, "")
        if not isinstance(connector, str) or len(connector) > 256 or any(ord(char) < 32 for char in connector):
            raise ValueError(f"Invalid Aqueous {key}")
        value[key] = connector
    if "workspace" in settings:
        workspace = settings["workspace"]
        if type(workspace) is not int or not 1 <= workspace <= 1024:
            raise ValueError("Workspace must be a positive integer")
        value["workspace"] = workspace
    if "size" in settings:
        size = settings["size"]
        if not isinstance(size, str) or not (size == "native" or re.fullmatch(r"[1-9][0-9]{0,4}x[1-9][0-9]{0,4}", size)):
            raise ValueError("Size must be native or WxH")
        value["size"] = size
    return value


def generate_rules(app_id: str, settings: dict) -> str:
    app_id = _identifier(app_id)
    value = _settings(settings)
    layout = "game-mode" if value["layout"] == "game" else "float"
    # Wayland app_id and XWayland WM_CLASS are distinct matchers (OR rules).
    extra = "".join(f"{key} = {json.dumps(value[key])}\n" for key in
                    ("output", "workspace", "anchor", "size", "buffer_scale_policy", "blur", "opacity") if key in value)
    if "scaleFilter" in value:
        extra += f"scale_filter = {json.dumps(value['scaleFilter'])}\n"
    if value["disableEffects"]:
        extra += "gameopti_disable_effects = true\n"
    if value["keepRender"]:
        extra += "keep_render = true\n"
    return "".join(f'[[window]]\n{matcher} = {json.dumps(app_id)}\nlayout = "{layout}"\nfullscreen = {str(value["fullscreen"]).lower()}\n{extra}\n' for matcher in ("app_id", "class"))


def outputs_toml(value: dict) -> str:
    """Nested output mode/scale; outputs without advertised modes accept any WxH."""
    lines = []
    if value.get("resolution"):
        refresh = value.get("refresh") or 0
        lines.append(f'mode = "{value["resolution"]}' + (f'@{refresh:g}' if refresh else "") + '"')
    if value.get("outputScale"):
        lines.append(f'scale = {float(value["outputScale"])}')
    return '[[output]]\nname = "*"\n' + "".join(line + "\n" for line in lines) if lines else ""


def launch_arguments(value: dict) -> tuple[list[str], dict[str, str]]:
    flags = [] if value.get("xwayland", True) else ["-no-xwayland"]
    if value.get("xwayland", True) and value.get("xwaylandScaling", "legacy") != "legacy":
        flags += ["-xwayland-scaling", value["xwaylandScaling"]]
    env = {name: value[key] for key, name in LAUNCH_ENVIRONMENT.items()
           if value.get(key, LAUNCH_CHOICES[key][0]) != LAUNCH_CHOICES[key][0]}
    return flags, env


def rules_path(root: Path = GAMES_CONFIG_DIR) -> Path:
    return Path(root) / "aqueous" / "rules.toml"


def _markers(app_id):
    token = _identifier(app_id)
    return f"# BEGIN GameOpti {token}\n", f"# END GameOpti {token}\n"


def _update_rules(app_id, settings, path):
    path = Path(path)
    with _lock:
        original = path.read_text(encoding="utf-8") if path.exists() else ""
        tomllib.loads(original)
        start, end = _markers(app_id)
        pattern = re.compile(r"^" + re.escape(start) + r".*?^" + re.escape(end), re.M | re.S)
        if (start in original or end in original) and not pattern.search(original):
            raise ValueError("Incomplete GameOpti rule markers; file left untouched")
        updated = pattern.sub("", original)
        if settings is not None:
            if updated and not updated.endswith("\n"):
                updated += "\n"
            updated += start + generate_rules(app_id, settings) + end
        tomllib.loads(updated)
        if updated != original:
            _atomic_write(path, updated)


def write_rules(app_id: str, settings: dict, *, path: Path | None = None) -> None:
    _update_rules(app_id, settings, path or rules_path())


@contextmanager
def session_files(key, scope, *, root=GAMES_CONFIG_DIR):
    """Private rules (and outputs when set) for the nested instance, as environment overrides.

    wm.toml/input.toml/layout.toml stay the user's: they hold the keyboard layout.
    """
    with session_rules(key, scope, root=root) as rules:
        env = {"AQUEOUS_RULES": str(rules)}
        outputs = outputs_toml(_settings(scope))
        if outputs:
            path = rules.with_name("outputs.toml")
            path.write_text(outputs)
            env["AQUEOUS_OUTPUTS"] = str(path)
        yield env


@contextmanager
def session_rules(key, scope, *, root=GAMES_CONFIG_DIR):
    """Private nested-instance configuration; never mutate live desktop rules.

    Native buffer scaling avoids integer-ceil over-rendering. This is a supported
    rule, not GPU scheduling or proof of FPS improvement. No undocumented effects.
    """
    settings = dict(scope)
    profile = Path(root) / validate_game_key(key) / 'gpu-memory.json'
    value = json.loads(profile.read_text()) if profile.exists() else {}
    if value.get('smartScope') and value.get('smartMode') in {'balanced', 'performance'}:
        settings['buffer_scale_policy'] = 'native'
    with tempfile.TemporaryDirectory(prefix='gameopti-aqueous-rules-') as directory:
        path = Path(directory) / 'rules.toml'
        write_rules(scope['appId'], settings, path=path)
        yield path


def remove_rules(app_id: str, *, path: Path | None = None) -> None:
    _update_rules(app_id, None, path or rules_path())


def _default_matcher(key: str) -> str:
    if key.isdigit():
        return "steam_app_" + key
    try:
        return _identifier(key)
    except ValueError:
        return "gameopti-" + sha256(key.encode()).hexdigest()[:24]


def _without_default_workspace(settings):
    workspace = settings.get("workspace")
    if "workspace" in settings and (workspace is None or (type(workspace) is int and workspace == 0)):
        return {key: value for key, value in settings.items() if key != "workspace"}
    return settings


def _scope_settings(key, value, root):
    matcher = _identifier(value.get("appId", _default_matcher(key)))
    return {**_settings(_without_default_workspace(value)), "scope": value["scope"],
            "rulesPath": str(rules_path(root)), "appId": matcher}


def load_profile(app_id, *, root: Path = GAMES_CONFIG_DIR) -> dict:
    key = validate_game_key(app_id)
    path = Path(root) / key / "scope.json"
    value = json.loads(path.read_text()) if path.exists() else {"scope": "legacy"}
    if (not isinstance(value, dict) or not isinstance(value.get("scope"), str)
            or value["scope"] not in SCOPES | {"legacy"}):
        raise ValueError("Invalid scope profile")
    return _scope_settings(key, value, root)


def update_selection(selection, scope, options=None):
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("Invalid scope selection")
    if options is not None and not isinstance(options, dict):
        raise ValueError("Aqueous options must be a mapping")
    options = options or {}
    matcher = _identifier(options.get("appId") or selection["appId"])
    return {**_settings(_without_default_workspace({**selection, **options})), "scope": scope,
            "appId": matcher, "rulesPath": selection["rulesPath"]}


@contextmanager
def profile_update(app_id, settings, *, root: Path = GAMES_CONFIG_DIR):
    key = validate_game_key(app_id)
    if settings is None:
        yield
        return
    scope = settings.get("scope", "none")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("Invalid scope selection")
    matcher = _identifier(settings.get("appId") or _default_matcher(key))
    value = {**_settings(settings), "scope": scope, "appId": matcher}
    scope_path = Path(root) / key / "scope.json"
    with _lock:
        path = rules_path(root)
        originals = {entry: entry.read_text() if entry.exists() else None for entry in (scope_path, path)}
        old_matcher = load_profile(key, root=root)["appId"]
        try:
            if old_matcher != matcher:
                remove_rules(old_matcher, path=path)
            if scope == "aqueous":
                write_rules(matcher, value, path=path)
            else:
                remove_rules(matcher, path=path)
            _atomic_write(scope_path, json.dumps(value, indent=2) + "\n")
            yield
        except BaseException:
            for entry, original in originals.items():
                if original is None:
                    entry.unlink(missing_ok=True)
                else:
                    _atomic_write(entry, original)
            raise


def save_profile(app_id, settings, *, root: Path = GAMES_CONFIG_DIR) -> dict:
    with profile_update(app_id, settings, root=root):
        return load_profile(app_id, root=root)


def select_scope(profile, *, root=GAMES_CONFIG_DIR, selection=None, allow_aqueous=True,
                 environment=None, gamescope_available=True, probe_aqueous=False):
    warning = ""
    if selection is None:
        try:
            selection = load_profile(profile.app_id, root=root)
        except (OSError, ValueError) as error:
            selection = _scope_settings(profile.app_id, {"scope": "legacy"}, root)
            warning = f"Optional scope profile ignored: {error}"
    selection = dict(selection)
    environment = os.environ if environment is None else environment
    scope = selection["scope"]
    if scope == "legacy":
        selected = "gamescope" if profile.gamescope_enabled and profile.gamescope_mode != "disabled" else "none"
    else:
        selected = scope
    display = bool(environment.get("WAYLAND_DISPLAY") or environment.get("DISPLAY"))
    supported = allow_aqueous and runner_supported()
    can_activate = scope == "aqueous" and supported and display
    available = scope == "aqueous" and (can_activate or probe_aqueous) and is_available()
    active = can_activate and available
    effective = ("aqueous" if active else "gamescope" if selected == "gamescope" and gamescope_available
                 else "none")
    selection.update(selected=selected, effective=effective, explicit=scope != "legacy", active=active,
                     available=available,
                     host=bool(os.environ.get("FLATPAK_ID")))
    if scope == "aqueous" and not active:
        if not supported:
            selection["unavailableReason"] = "Aqueous needs native Steam and a supported GameOpti runner"
        elif not display:
            selection["unavailableReason"] = "The runner has no parent display for Aqueous"
        else:
            selection["unavailableReason"] = "The runner could not find a working Aqueous installation"
        warning = ("Aqueous needs an available installation, a parent display and the native Steam runner. "
                   "GameOpti launches without a compositor wrapper.")
    if selected == "gamescope" and not gamescope_available:
        warning = "Gamescope is unavailable. GameOpti launches without a compositor wrapper."
    if scope in {"none", "aqueous"} or (selected == "gamescope" and not gamescope_available):
        profile = replace(profile, gamescope_enabled=False)
    elif scope == "gamescope":
        profile = replace(profile, gamescope_enabled=True, gamescope_mode="native" if profile.gamescope_mode == "disabled" else profile.gamescope_mode)
    return profile, selection, warning


def _file_sha256(path, *, identity=None):
    try:
        with Path(path).open("rb") as handle:
            details = os.fstat(handle.fileno())
            device = f"{os.major(details.st_dev):02x}:{os.minor(details.st_dev):02x}"
            if (stat.S_ISREG(details.st_mode) and details.st_size <= 128 * 1024 * 1024
                    and (identity is None or (device, str(details.st_ino)) == identity)):
                return file_digest(handle, "sha256").hexdigest()
    except OSError:
        pass
    return None


def _process_graphics_state(proc):
    libraries = {}
    nodes = set()
    try:
        with (proc / "maps").open(encoding="utf-8", errors="replace") as handle:
            lines = handle.read(1024 * 1024).splitlines()
        for line in lines:
            columns = line.split(maxsplit=5)
            if len(columns) != 6:
                continue
            path = columns[5]
            if path.startswith("/") and _GRAPHICS_LIBRARY.fullmatch(Path(path).name):
                libraries[path] = (columns[3], columns[4])
    except OSError:
        pass
    try:
        for descriptor in (proc / "fd").iterdir():
            try:
                target = os.readlink(descriptor)
            except OSError:
                continue  # The compositor can close the descriptor while we sample.
            if _RENDER_NODE.fullmatch(os.fsencode(target)):
                nodes.add(target)
    except OSError:
        pass
    return libraries, nodes


def launch_nested(app_id: str, command: str, *, rules_path: Path | None = None, environment=None,
                  flags=(), extra_env=None, capture_stderr=False, diagnostics=None, runner=None) -> subprocess.Popen:
    """Start -c inside the compositor's child environment, not the parent display.

    The command string is parsed as argv, then quoted again; shell operators are
    never interpreted. A private completion file captures the game's exit code.
    """
    global _process, _temporary
    _identifier(app_id)
    argv = shlex.split(command)
    if not argv:
        raise ValueError("Empty game command")
    with _lock:
        if _process is not None:
            raise RuntimeError("A GameOpti nested instance is already owned")
        binary = executable() if runner is None else runner.get("path")
        if not binary:
            raise FileNotFoundError("Aqueous not installed")
        env = dict(os.environ if environment is None else environment)
        if not (env.get("WAYLAND_DISPLAY") or env.get("DISPLAY")):
            raise ValueError("Nested Aqueous requires a parent Wayland or X11 display")
        env["WLR_BACKENDS"] = "wayland" if env.get("WAYLAND_DISPLAY") else "x11"
        # Same nested policy hints as upstream launch_aqueous.sh.
        env["AQUEOUS_NESTED"] = "1"
        env["AQUEOUS_MOD"] = "Alt"
        if rules_path is not None:
            env["AQUEOUS_RULES"] = str(Path(rules_path).resolve())
        env.update(extra_env or {})

        # Steam's XCB preload can block XWayland startup inside the compositor.
        # Restore the original overlay environment only for the game command.
        game_unset = []
        game_environment = []
        preloads = re.findall(r"[^:\s]+", env.get("LD_PRELOAD", ""))
        compositor_preloads = [
            library for library in preloads if Path(library).name != "gameoverlayrenderer.so"
        ]
        if compositor_preloads != preloads:
            game_environment.append(f"LD_PRELOAD={env.pop('LD_PRELOAD')}")
            if compositor_preloads:
                env["LD_PRELOAD"] = ":".join(compositor_preloads)
        overlay_guard = "DISABLE_VK_LAYER_VALVE_steam_overlay_1"
        if env.get("ENABLE_VK_LAYER_VALVE_steam_overlay_1") == "1" and env.get(overlay_guard) != "1":
            if overlay_guard in env:
                game_environment.append(f"{overlay_guard}={env[overlay_guard]}")
            else:
                game_unset.extend(["-u", overlay_guard])
            env[overlay_guard] = "1"
        if game_unset or game_environment:
            argv = ["env", *game_unset, *game_environment, *argv]

        if diagnostics is not None:
            diagnostics.update({
                "executable": {"path": os.path.realpath(binary), "sha256": _file_sha256(binary)},
                "runner": runner if runner is not None else {"path": os.path.realpath(binary)},
                "arguments": [*flags, "-c", "<game command>"],
                "environment": {key: env[key][:4096] for key in _DIAGNOSTIC_ENVIRONMENT if key in env},
                "steamOverlayPreloadStripped": compositor_preloads != preloads,
            })

        temporary = tempfile.TemporaryDirectory(prefix="gameopti-aqueous-")
        directory = Path(temporary.name)
        # -c starts only after Aqueous has established its own display environment.
        # Record the init process group for cleanup: Aqueous creates a separate one.
        script = f'printf "%s\\n" "$$" > {shlex.quote(str(directory / "child"))}; sleep 0.5; printf "1\\n" > {shlex.quote(str(directory / "started"))}; {shlex.join(argv)}; result=$?; printf "%s\\n" "$result" > {shlex.quote(str(directory / "completed"))}; exit "$result"'
        # Query only this nested compositor, never the parent's display/socket.
        display_file = shlex.quote(str(directory / "display"))
        script = f'printf "%s\\n%s\\n%s\\n" "$WAYLAND_DISPLAY" "${{AQUEOUS_SOCKET-}}" "${{AQUEOUS_INSTANCE-}}" > {display_file}; ' + script
        try:
            process = subprocess.Popen([binary, *flags, "-c", script], env=env, start_new_session=True,
                                       shell=False, stderr=subprocess.PIPE if capture_stderr else None)
        except BaseException:
            temporary.cleanup()
            raise
        _process, _temporary = process, temporary
        return process


def wait_nested(*, timeout=None, heartbeat=None, start_timeout=15) -> int:
    with _lock:
        process, temporary = _process, _temporary
    if process is None:
        raise RuntimeError("No owned nested process")
    deadline = time.monotonic() + timeout if timeout else None
    start_deadline = time.monotonic() + start_timeout
    while True:
        completed = Path(temporary.name) / "completed"
        if completed.exists():
            text = completed.read_text().strip()
            if text:
                return int(text)
        started = (Path(temporary.name) / "started").exists()
        exit_code = process.poll()
        if exit_code is not None:
            if started:
                raise OSError(f"Aqueous exited before the game finished (code {exit_code})")
            raise OSError(f"Aqueous exited before starting the game (code {exit_code})")
        if not started and time.monotonic() >= start_deadline:
            raise TimeoutError("Aqueous game did not start before the startup deadline")
        if deadline and time.monotonic() >= deadline:
            raise TimeoutError("Nested game did not finish")
        if heartbeat:
            heartbeat()
        time.sleep(0.1)


def stop_nested() -> bool:
    global _process, _temporary
    with _lock:
        if _process is None:
            return False
        terminated = False
        try:
            child_file = Path(_temporary.name) / "child"
            if child_file.exists():
                try:
                    child = int(child_file.read_text().strip())
                    if child > 1 and os.getpgid(child) == child:
                        os.killpg(child, signal.SIGTERM)
                except (ValueError, ProcessLookupError, PermissionError):
                    pass
            if _process.poll() is None:
                _process.terminate()
                terminated = True
                try:
                    _process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    _process.kill()
                    _process.wait(timeout=3)
            # Clean up our own group only (never pkill a user's compositor).
            try:
                os.killpg(_process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        finally:
            _temporary.cleanup()
            _process = _temporary = None
        return terminated


def wrap_plan(plan, scope, app_id, *, root=GAMES_CONFIG_DIR, environment=None, prepare_host=True):
    """Native-only wrapper retaining the original command suffix and hooks."""
    if not scope.get("active"):
        return plan
    if scope.get("host"):
        bridge = ensure_host_bridge() if prepare_host else host_bridge_path()
        prefix = ["/usr/bin/python3", str(bridge)]
    else:
        prefix = [sys.executable, "-m", "game_optimization_linux.services.aqueous"]
    prefix += [str(app_id), str(root), "--"]
    from .optimization_runtime import compositor_environment_boundary

    game_environment = {**(environment or {}), **plan.environment}
    restore, removed, overrides = compositor_environment_boundary(game_environment)
    if restore:
        prefix.extend(["env", *(f"{key}={value}" for key, value in sorted(restore.items()))])
    command = [*prefix, *plan.command]
    return replace(
        plan, executable=command[0], arguments=tuple(command[1:]), wrappers=("Aqueous", *plan.wrappers),
        wrapper_environment_removed=removed, wrapper_environment_overrides=overrides,
        environment_restore_keys=tuple(sorted(restore)),
    )


def sample_vram() -> dict:
    """Point samples only: never mistake post-exit VRAM for in-game peak VRAM."""
    binary = shutil.which("nvidia-smi")
    if binary:
        try:
            result = subprocess.run([binary, "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3, check=False)
            values = [float(line.strip()) for line in result.stdout.splitlines()]
            if result.returncode == 0 and values:
                return {"available": True, "source": "nvidia-smi", "gpus": [{"index": i, "memoryUsedMiB": v} for i, v in enumerate(values)]}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    # AMD's read-only sysfs counter is per DRM device, without rocm-smi text parsing.
    values = []
    for path in sorted(Path("/sys/class/drm").glob("card[0-9]*/device/mem_info_vram_used")):
        try:
            values.append({"device": path.parents[1].name, "memoryUsedMiB": int(path.read_text()) / 1048576})
        except (OSError, ValueError):
            pass
    return {"available": bool(values), "source": "amdgpu-sysfs", "gpus": values} if values else {"available": False, "gpus": []}


def record_history(app_id, payload, *, root=GAMES_CONFIG_DIR):
    path = Path(root) / validate_game_key(app_id) / "scope-history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(json.dumps({"recordedAt": datetime.now(UTC).isoformat(), **payload}) + "\n")


def _record_launch(path, payload):
    try:
        _atomic_write(path, json.dumps({"recordedAt": datetime.now(UTC).isoformat(), **payload}) + "\n")
    except OSError as error:
        print(f"Aqueous launch report unavailable: {error}", file=sys.stderr)


def last_history(app_id, *, root=GAMES_CONFIG_DIR):
    directory = Path(root) / validate_game_key(app_id)
    history = None
    try:
        # Bound the read even after many sessions.
        with (directory / "scope-history.jsonl").open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 65536))
            lines = handle.read().splitlines()
            history = json.loads(lines[-1]) if lines else None
    except (OSError, ValueError):
        pass
    try:
        with (directory / "scope-last-launch.json").open("rb") as handle:
            latest = json.loads(handle.read(32768))
    except (OSError, ValueError):
        latest = None
    if isinstance(latest, dict) and (
        not isinstance(history, dict) or str(latest.get("recordedAt", "")) >= str(history.get("recordedAt", ""))
    ):
        return latest
    return history if isinstance(history, dict) else None


def fps_from_log(path, *, since):
    from .performance_analysis import MangoHudLogParser
    try:
        path = Path(path)
        if path.stat().st_mtime < since:
            return None
        measurement = MangoHudLogParser().parse(path)
        return {"averageFps": measurement.average_fps, "onePercentLowFps": measurement.one_percent_low_fps,
                "samples": measurement.samples, "source": str(path), "limitations": list(measurement.limitations)}
    except (OSError, ValueError):
        return None


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 4 or args[2] != "--":
        print("Aqueous wrapper requires APP_ID ROOT -- COMMAND", file=sys.stderr)
        return 2
    app_id, root = validate_game_key(args[0]), Path(args[1])
    command = args[3:]
    before = sample_vram()
    started_at = time.time()
    result = 2
    launch_state = "completed"
    launch_error = ""
    previous = {}
    rules_context = None
    process = None
    stderr_reader = None
    stderr_tail = bytearray()
    stderr_truncated = False
    last_published = None
    runner = {}
    launch_path = root / app_id / "scope-last-launch.json"
    diagnostics_path = root / app_id / "scope-launch-diagnostics.json"
    diagnostics = None
    try:
        if (launch_path.parent / "scope-launch-diagnostics.enabled").is_file():
            diagnostics = {}
    except OSError:
        pass
    last_diagnostics = None
    diagnostics_lock = threading.Lock()
    mapped_libraries = {}
    render_nodes = set()
    open_render_nodes = set()
    presentation_failures = set()
    nested_wayland = {}
    nested_marker = re.compile(rb"GameOpti nested (fullscreen placement|fullscreen output|fullscreen|pointer): ([a-z]+)")
    progress = {"compositorStarted": False, "compositorReady": False, "childLaunchAttempted": False,
                "compositorExitCode": None, "compositorStoppedByRunner": False, "childExitCode": None}

    def sample_process():
        libraries, nodes = _process_graphics_state(Path(f"/proc/{process.pid}"))
        with diagnostics_lock:
            mapped_libraries.update(libraries)
            open_render_nodes.update(nodes)

    def collect_stderr(stream):
        nonlocal stderr_truncated
        pending = b""
        sample_until = time.monotonic() + 15
        last_sample = 0
        with stream:
            while chunk := stream.read1(4096):
                stderr_tail.extend(chunk)
                if len(stderr_tail) > _STDERR_TAIL_BYTES:
                    stderr_truncated = True
                    del stderr_tail[:-_STDERR_TAIL_BYTES]
                observed, _, pending = (pending + chunk).rpartition(b"\n")
                pending = pending[-256:]
                with diagnostics_lock:
                    for key, state in nested_marker.findall(observed):
                        nested_wayland[key.decode()] = state.decode()
                if diagnostics is not None:
                    with diagnostics_lock:
                        render_nodes.update(node.decode("ascii") for node in _RENDER_NODE.findall(observed))
                        presentation_failures.update(_PRESENTATION_FAILURE.findall(observed))
                    now = time.monotonic()
                    if now < sample_until and now - last_sample >= 0.1:
                        sample_process()
                        last_sample = now
                try:
                    sys.stderr.buffer.write(chunk)
                    sys.stderr.buffer.flush()
                except (AttributeError, OSError, ValueError):
                    pass

    def read_progress():
        if _temporary is None:
            return []
        directory = Path(_temporary.name)
        try:
            lines = (directory / "display").read_text().splitlines()
        except OSError:
            lines = []
        if lines and lines[0]:
            progress["compositorReady"] = True
        if (directory / "started").exists():
            progress["childLaunchAttempted"] = True
        return lines

    def publish(payload):
        nonlocal last_published, last_diagnostics
        diagnostic = {
            "scope": "aqueous", **payload, **progress, "runner": runner,
            "stderrTail": bytes(stderr_tail[-_STDERR_TAIL_BYTES:]).decode("utf-8", errors="ignore"),
            "stderrTruncated": stderr_truncated,
        }
        if diagnostic != last_published:
            _record_launch(launch_path, diagnostic)
            last_published = diagnostic
        if diagnostics is not None:
            if process is not None and process.returncode is None and time.time() - started_at < 15:
                sample_process()
            with diagnostics_lock:
                libraries = dict(mapped_libraries)
                snapshot = {**diagnostics, **progress, "launchState": payload["launchState"],
                            "openRenderNodes": sorted(open_render_nodes), "renderNodesInLog": sorted(render_nodes),
                            "presentationFailures": [
                                {"output": output.decode("ascii"), "error": error.decode("ascii")}
                                for output, error in sorted(presentation_failures)
                            ]}
            snapshot["mappedLibraries"] = {
                path: {"device": device, "inode": inode,
                       "sha256": _file_sha256(path, identity=(device, inode)) if "exitCode" in payload else None}
                for path, (device, inode) in libraries.items()
            }
            if snapshot != last_diagnostics:
                _record_launch(diagnostics_path, snapshot)
                last_diagnostics = snapshot

    publish({"launchState": "starting"})
    try:
        scope = load_profile(app_id, root=root)
        runner = selected_info()
        if not runner.get("path"):
            launch_state = "fallback"
            launch_error = "Aqueous installation was unavailable at launch"
            print(f"Aqueous: {launch_error}; starting directly", file=sys.stderr)
            progress["childLaunchAttempted"] = True
            result = subprocess.call(command, shell=False)
            progress["childExitCode"] = result
            return result
        rules_context = session_files(app_id, scope, root=root)
        session_env = rules_context.__enter__()
        if diagnostics is not None:
            diagnostics["generatedConfig"] = {}
            for name, path in session_env.items():
                try:
                    with Path(path).open(encoding="utf-8") as handle:
                        diagnostics["generatedConfig"][name] = handle.read(4096)
                except OSError:
                    pass
        def interrupted(number, _frame):
            raise InterruptedError(f"Aqueous launch interrupted by signal {number}")
        for number in (signal.SIGTERM, signal.SIGINT):
            previous[number] = signal.signal(number, interrupted)
        flags, launch_env = launch_arguments(scope)
        runner = {**runner, "path": os.path.realpath(runner["path"])}
        print(f"Aqueous runner selected: {runner['path']} ({runner['version'] or 'unknown'} + {runner['variant']})",
              file=sys.stderr, flush=True)
        if os.environ.get("WAYLAND_DISPLAY") and runner["patchApplied"]:
            flags += ["-log-level", "info"]
            launch_env.update(
                AQUEOUS_GAMEOPTI_FULLSCREEN="1" if scope["outerFullscreen"] else "0",
                AQUEOUS_GAMEOPTI_CAPTURE="1" if scope["capturePointer"] else "0",
                AQUEOUS_GAMEOPTI_HOST_OUTPUT=scope["hostOutput"],
            )
        process = launch_nested(scope["appId"], shlex.join(command), flags=flags,
                                extra_env={**launch_env, **session_env}, capture_stderr=True, diagnostics=diagnostics, runner=runner)
        progress["compositorStarted"] = True
        stderr_reader = threading.Thread(target=collect_stderr, args=(process.stderr,), daemon=True)
        stderr_reader.start()
        next_observation = 0
        control = control_executable(runner["path"])

        def observe_window():
            nonlocal next_observation
            if time.monotonic() < next_observation:
                return
            next_observation = time.monotonic() + 2
            values = read_progress()
            publish({"launchState": "running" if progress["childLaunchAttempted"] else "starting"})
            if len(values) < 3 or not values[0]:
                return
            env = dict(os.environ)
            env.update(WAYLAND_DISPLAY=values[0], AQUEOUS_SOCKET=values[1], AQUEOUS_INSTANCE=values[2])
            observation = window_observation(scope["appId"], environment=env, control=control, version=runner["version"])
            observation["outputs"] = query_outputs(environment=env, control=control)
            with diagnostics_lock:
                host = dict(nested_wayland)
            observation["outerFullscreen"] = {
                "requested": scope["outerFullscreen"],
                "applied": {"on": True, "off": False}.get(host.get("fullscreen"), "unknown"),
                "hostOutput": scope["hostOutput"], "targetRequest": host.get("fullscreen output", "unknown"),
                "placement": host.get("fullscreen placement", "unknown"),
            }
            observation["outerPointer"] = {
                "requested": scope["capturePointer"], "state": host.get("pointer", "unknown"),
            }
            observation["adaptiveSync"] = {
                "requested": bool(scope.get("adaptiveSync", False)), "applied": "unknown",
                "reason": "nested output state is not the physical KWin output",
            }
            _atomic_write(root / app_id / "scope-window.json", json.dumps(observation) + "\n")

        result = wait_nested(heartbeat=observe_window)
        progress["childExitCode"] = result
        if result:
            launch_state = "game_failed"
    except (OSError, ValueError, RuntimeError) as error:
        launch_error = str(error)
        if isinstance(error, InterruptedError):
            launch_state = "interrupted"
        elif launch_state == "fallback":
            launch_state = "direct_launch_failed"
        elif _temporary is not None and (Path(_temporary.name) / "started").exists():
            launch_state = "compositor_failed"
        else:
            launch_state = "startup_failed"
        print(f"Aqueous: {launch_error}", file=sys.stderr)
    finally:
        read_progress()
        progress["compositorStoppedByRunner"] = stop_nested()
        if process is not None:
            progress["compositorExitCode"] = process.returncode
        if stderr_reader is not None:
            stderr_reader.join(timeout=0.5)
        if rules_context is not None:
            rules_context.__exit__(None, None, None)
        for number, handler in previous.items():
            signal.signal(number, handler)
        history = {"scope": "aqueous", "launchState": launch_state, "error": launch_error,
                   "before": before, "exitCode": result, "fps": None, **progress,
                   "sampleTiming": "before-start/after-exit",
                   "fpsSource": "Current Performance Analysis MangoHud recording, when present"}
        try:
            _atomic_write(root / app_id / "scope-window.json", json.dumps({
                "available": False, "focused": None, "state": "finished", "pointerCapture": {
                    "released": True, "releaseOnFocusLoss": True}, "observedAt": time.time()}) + "\n")
        except OSError as error:
            print(f"Aqueous window status unavailable: {error}", file=sys.stderr)
        try:
            # Reuse real current MangoHud recordings only, never an old baseline.
            if __package__:
                from .performance_session import BaselineSessionRepository
                log = BaselineSessionRepository().newest_log(app_id)
            else:
                log = None  # host bridge has no GUI/parser dependencies
            history["fps"] = fps_from_log(log, since=started_at) if log else None
            history["after"] = sample_vram()
            record_history(app_id, history, root=root)
        except (OSError, ImportError) as error:
            print(f"Aqueous history unavailable: {error}", file=sys.stderr)
        publish(history)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
