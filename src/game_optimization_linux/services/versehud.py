"""Private, one-launch VerseHUD capture helper."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile

from ..config import PACKAGE_DIR, STATE_DIR

UNAVAILABLE = "Recording unavailable. VerseHUD requires Vulkan, DXVK or VKD3D and cannot record native OpenGL."
PROTECTED = "Recording is disabled for games with anti-cheat."
LAYER = "libVkLayer_gameopt_perf.so"
GUARDED = set("10 240 300 320 440 500 550 570 730 4000 10190 42690 202990 252490 359550 578080 1172470".split())
GUARDS = re.compile(r"easyanticheat|battleye|start_protected_game|^equ8|nprotect|gameguard|xigncode|punkbuster|^pbsvc|anticheatexpert", re.I)


def guarded(key: str, folder: Path) -> bool:
    if key in GUARDED:
        return True
    level = [folder]
    remaining = 4000
    for _ in range(4):
        below = []
        for directory in level:
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if GUARDS.search(entry.name):
                            return True
                        if entry.is_dir(follow_symlinks=False):
                            below.append(entry.path)
                        remaining -= 1
                        if not remaining:
                            return False
            except OSError:
                continue
        level = below
    return False


def helper(external: Path | None = None) -> Path:
    override = os.getenv("GAMEOPT_VERSEHUD_DIR")
    roots = [Path(override)] if override else [
        prefix / "libexec/versehud" for prefix in
        (PACKAGE_DIR.parent.parent, Path(sys.prefix), Path("/app"), Path("/usr"))
    ]
    root = next((p for p in roots if p.is_absolute() and (p / "gop-capture").is_file()), None)
    if not root or not os.access(root / "gop-capture", os.X_OK) or not (root / LAYER).is_file():
        raise FileNotFoundError(UNAVAILABLE)
    if external is None and override:
        return root / "gop-capture"
    # Proton runs games in a container that sees the home folder, but not /usr, /app or an AppImage
    target = (external or STATE_DIR) / "versehud"
    for name in ("gop-capture", LAYER, "lib32/" + LAYER):
        source, dest = root / name, target / name
        if not source.is_file():
            dest.unlink(missing_ok=True)
            continue
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as fresh:
            temporary = Path(fresh.name)
            try:
                with source.open("rb") as stream:
                    shutil.copyfileobj(stream, fresh)
                fresh.flush()
                temporary.chmod(0o700)
                temporary.replace(dest)
            finally:
                temporary.unlink(missing_ok=True)
    return target / "gop-capture"


def prepare(session, external: Path | None = None) -> dict[str, str]:
    """The host shell falls back only if the child has never started."""
    logs = session.log_directory
    if session.app_id in GUARDED:
        return {}
    try:
        binary = helper(external)
        prefix = shlex.join([str(binary), "run", "--duration", "3600",
                             "--game-key", session.app_id, "--state", str(logs),
                             "--out", str(logs / "session.gobench"), "--"])
        marker = shlex.quote(str(logs / "started"))
        cancelled = shlex.quote(str(logs / "cancelled"))
        script = f"""#!/bin/sh
# the HUD of the VerseHUD application would be a second recorder in the same game
case "${{1##*/}}" in versehud-run) shift ;; esac
unset GAMEOPT_HUD MANGOHUD MANGOHUD_CONFIG MANGOHUD_CONFIGFILE
export DISABLE_MANGOHUD=1
for key in LD_PRELOAD VK_INSTANCE_LAYERS; do
    case "$key" in
        LD_PRELOAD) list=$LD_PRELOAD ;;
        *) list=$VK_INSTANCE_LAYERS ;;
    esac
    clean=
    old=$IFS
    IFS=' :'
    set -f
    for item in $list; do
        case "$item" in *[Mm][Aa][Nn][Gg][Oo][Hh][Uu][Dd]*) continue ;; esac
        clean=$clean${{clean:+:}}$item
    done
    IFS=$old
    export "$key=$clean"
done
if [ ! -f {marker} ] && [ ! -f {cancelled} ]; then
    {prefix} /bin/sh -c '
        # Vulkan ignores VK_ADD_IMPLICIT_LAYER_PATH when the launcher sets an override.
        if [ -n "$VK_IMPLICIT_LAYER_PATH" ] && [ -n "$GAMEOPT_PERF_DIR" ]; then
            export VK_IMPLICIT_LAYER_PATH="$GAMEOPT_PERF_DIR:$VK_IMPLICIT_LAYER_PATH"
        fi
        touch "$0" || exit 1
        exec "$@"
    ' {marker} "$@"
    code=$?
    [ ! -f {marker} ] || exit "$code"
fi
exec "$@"
"""
        with session.config_path.open("x", encoding="utf-8") as file:
            file.write(script)
        session.config_path.chmod(0o700)
    except OSError:
        return {}
    return {"GAMEOPT_CAPTURE": str(session.config_path), "MANGOHUD": "0"}


def stop(logs: Path) -> None:
    try:
        (logs / "cancelled").touch(exist_ok=False)
    except OSError:
        pass
    for state in logs.glob("*.json"):
        if state.stem.isdigit():
            try:
                with state.with_suffix(".cmd").open("x") as command:
                    command.write("stop\n")
            except OSError:
                pass


def has_state(logs: Path, field: str) -> bool:
    for state in logs.glob("*.json"):
        if state.stem.isdigit() and not state.is_symlink():
            try:
                if state.stat().st_size < 4096 and json.loads(state.read_text()).get(field):
                    return True
            except (OSError, ValueError, AttributeError):
                continue
    return False
