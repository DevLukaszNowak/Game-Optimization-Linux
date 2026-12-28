"""Which compression engine a game gets, and whether something needs attention."""

import os
from pathlib import Path

from ..models import Launcher
from .steam_launch import uses_flatpak_steam

# Local filesystems without native compression where the writable SquashFS
# library workflow applies. squashfs_host.py keeps the matching host-side list.
SQUASHFS_FILESYSTEMS = ("ext4", "xfs")
MANAGED_LINK = ".game-optimization-squashfs/merged/live"
SQUASHFS_TOOLS = ("mksquashfs", "squashfuse", "fuse-overlayfs", "fusermount3", "findmnt", "python3")


def engine_for(game, filesystem: str) -> str:
    """Return "btrfs", "squashfs" or "" when neither can compress this game."""
    filesystem = filesystem.strip().casefold()
    path = Path(game.install_path)
    native = (game.launcher is Launcher.STEAM and not uses_flatpak_steam(game)
              and path.parent.name == "common" and path.parent.parent.name == "steamapps")
    # A library already managed by SquashFS keeps that engine on any filesystem.
    if native and _managed(path.parent.parent):
        return "squashfs"
    if filesystem == "btrfs":
        return "btrfs"
    if filesystem in SQUASHFS_FILESYSTEMS and native and _plain_layout(path):
        return "squashfs"
    return ""


def _managed(steamapps: Path) -> bool:
    try:
        return os.readlink(steamapps) == MANAGED_LINK
    except OSError:
        return False


def _plain_layout(game: Path) -> bool:
    """The layouts squashfs_host.py accepts: no links, one mount."""
    steamapps = game.parent.parent
    folders = (steamapps, game.parent, game)
    if any(folder.is_symlink() for folder in folders):
        return False
    try:
        return len({folder.stat().st_dev for folder in (steamapps.parent, *folders)}) == 1
    except OSError:
        return True  # Nothing to disprove it; the host check still runs before any change.


def engine_problem(engine: str, tools, btrfs_available: bool = True) -> tuple[str, list[str]]:
    """Return ("ready" | "missing" | "error" | "unchecked" | "", missing tools)."""
    if not engine:
        return "", []
    if engine == "btrfs":
        # btrfs runs where the app runs, so a failed host probe says nothing about it.
        return ("ready", []) if btrfs_available else ("missing", ["btrfs"])
    rows = tools.get("rows")
    if not rows:
        return ("error" if tools.get("error") else "unchecked"), []
    absent = {row["name"] for row in rows if row.get("source") == "missing"}
    missing = [name for name in SQUASHFS_TOOLS if name in absent]
    if tools.get("fuseAccess") is False:
        missing.append("/dev/fuse")
    return ("missing" if missing else "ready"), missing
