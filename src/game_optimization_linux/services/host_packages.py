"""Distro-aware package names and install commands for missing host tools."""

from . import host_distro


PACKAGES = {
    "btrfs": {"default": "btrfs-progs"},
    "compsize": {"debian": "btrfs-compsize", "default": "compsize"},
    "mksquashfs": {"default": "squashfs-tools"},
    "squashfuse": {"default": "squashfuse"},
    "fuse-overlayfs": {"default": "fuse-overlayfs"},
    "fusermount3": {"default": "fuse3"},
    "pkexec": {"debian": "pkexec", "default": "polkit"},
    "findmnt": {"fedora": "util-linux-core", "default": "util-linux"},
    "flatpak": {"default": "flatpak"},
    "python3": {"arch": "python", "default": "python3"},
}


def install_command(tools, distro):
    family = distro.get("family")
    commands = {"fedora": "sudo dnf install", "debian": "sudo apt install", "arch": "sudo pacman -S"}
    command = commands.get(family)
    if family == "fedora" and distro.get("atomic"):
        command = "rpm-ostree install"
    packages = list(dict.fromkeys(package_name(tool, distro) for tool in tools))
    return " ".join((command, *packages)) if command and packages else ""


def package_name(tool, distro):
    mapping = PACKAGES[tool]
    return mapping.get(distro.get("family"), mapping["default"])


def host_distribution():
    try:
        return host_distro.detect()
    except ValueError:
        return {}
