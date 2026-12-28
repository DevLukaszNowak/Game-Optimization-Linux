"""Whether a game offers upscaling at all, so it is never suggested blindly."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re
import time
from typing import Any, Iterable

_LIBRARY = re.compile(r"^(nvngx_dlss|libxess|(amd_fidelityfx|ffx_fsr|libffx_fsr)).*\.(dll|so)$", re.IGNORECASE)
_SETTING = re.compile(r"dlss|fsr|xess|upscal|screen_percentage|resolution_scale")
_MAX_DIRECTORIES = 3000
_MAX_DEPTH = 10  # Unreal Engine keeps DLSS eight folders deep
_MAX_SECONDS = 1.5


@lru_cache(maxsize=256)
def _has_library(root: str, _modified: int) -> bool:
    deadline = time.monotonic() + _MAX_SECONDS
    base = root.rstrip(os.sep).count(os.sep)
    for index, (directory, folders, files) in enumerate(os.walk(root)):
        if any(_LIBRARY.match(name) for name in files):
            return True
        if index >= _MAX_DIRECTORIES or time.monotonic() > deadline:
            break
        if directory.count(os.sep) - base >= _MAX_DEPTH:
            folders.clear()
    return False


def supports_upscaling(game: Any, knowledge: Any = None, setting_ids: Iterable[str] = ()) -> bool:
    """A known or detected upscaling option, or an upscaler library in the game."""

    if any(_SETTING.search(item) for item in setting_ids):
        return True
    app_id = str(getattr(game, "steam_app_id", "") or "")
    for document in getattr(knowledge, "documents", ()):
        if app_id and app_id in document.steam_app_ids:
            if any(_SETTING.search(setting.id) for setting in document.settings):
                return True
    root = str(getattr(game, "install_path", "") or "")
    try:
        modified = os.stat(root).st_mtime_ns if root else 0
    except OSError:
        return False
    return bool(root) and Path(root).is_dir() and _has_library(root, modified)


__all__ = ["supports_upscaling"]
