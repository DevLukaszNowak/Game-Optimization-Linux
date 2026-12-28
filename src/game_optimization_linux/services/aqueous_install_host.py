"""Aqueous installation on the host (stdlib only; copied next to host_distro.py).

Verbs: plan, build, remove (login user); arch-install, fedora-deps, debian-deps (root via pkexec).
Root verbs take nothing from the caller but the verb: package lists, URLs and keys are pinned here.
"""
from __future__ import annotations

import base64
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

try:
    from . import host_distro
    from . import aqueous
except ImportError:
    import host_distro
    import aqueous

VERSION = "1.4.1"
REPOSITORY = "https://github.com/Seafoam-Labs/Aqueous.git"
COMMIT = "6a61ecf347c1838ec468299f51145f8a68d67aca"
# Embedded copies let the standalone host bridge build without access to the app payload.
EFFECTS_PATCH = gzip.decompress(base64.b64decode(
    "H4sIAAAAAAAC/5VV247TMBB971eM9gE1tEnbvbC9CAmtQDwghAQSPCDUdeJJataxs7azJaD9d8ZJmnav7eYlrX3mzPVMuEhTCMNM"
    "OGCjROeFtsJpM2LXJerSjtb5yJQSLd2pVGTRX5FBfCCwJxTHP5Am52fIWBSxMzabniQwGY/fnJ72wjA82GdvMBgc7vfdOwiPz6bD"
    "NzDwr8kJ0EmqgBWFrL4zWWLf28zh9QeVCYXRV/o3hCus5vDzFxFZB+V0CDceunsUwI0WHP71wD+jEbxHKWI0zKGsgMUWlYPU6Bz0"
    "DRojOH5FLgwm7hNW/WDuI0DFKQTB+wEY/E1XFtwKO8b1SkukG6kZh1QbYKojC03LBj58SJgxlVAZ2Qvro48aFpFC3zoe5ZhHeC37"
    "PhW6HcLRFWKxNBQBmqMgqFminTN4CwUzFi+0lv06+QA0hWLxAXTRGzzvKmM56sKJJReWxRKXmKY+We/3X2Psn5r3Key+eJ6yW2z5"
    "fYDPYu9E00UUy9JXI2Xka/HIvS5YIlxFkEk03gHcNj9v9zUiZy5ZUeu6LmwOiLGdyc/tSVSX4LH0NzaLnnfY44dKGRsH+6W8BbZS"
    "PuNTHMfTKOKz8+ns9PRwKe9Q7ZfyDthLeTKdeSn719QruShjaBTpdUsVs86UJIpOliMgPTBIpCA9hnFJnTbQ9HsISlN94EZYEQvp"
    "e5ismMpI5qRCsAkqJAhHS6ys2jK2Y8NJj7yGrqkkeu09KSR9wiYh5K0Md9Qyh5hGeDNQw2ZIPOtHmsovNJUkeCqCdXXYXWVCS6Jv"
    "Aw9TgwiFQb9jmBNaRQ3NU4N932eXyY8VqmZl1FuE3rTEMkGm4DTUQxXBN3J2uRnByzajzcDN4fN2XCMm16yy5KDdu5Nm754Mzw9o"
    "ln9WzK6isuC0RTu5MHtRObT9V/Wk2ytRLO1akFM0QbB4sa1j9ipmLzXd6aC3HBxu+eS2eVkAm4LfMWuqWe8DKmdNkgrFZH8XZNCV"
    "RtUbqEW+hXEAE6jXR320aPo1q8V1Mj4+uF+FZAnmNIZLrWR1tznbpfksvO3HfvTdr9P9fXwP/Mx3ZI+b/ME8P6zlPROqeYamMEK5"
    "rvK3vf+Od50IUAkAAA=="
))
WINDOW_PATCH = gzip.decompress(base64.b64decode(
    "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"
    "x9emi6OXZItyEX/J3AhvkQ2E+i87icc/F0cAAA=="
))
GAMEOPTI_PATCH_SHA256 = aqueous.GAMEOPTI_PATCH_SHA256
WINDOW_PATCH_MARKER = aqueous.WINDOW_PATCH_MARKER
LEGACY_VERSION = "1.2.1"
SEAFOAM_KEY_URL = "https://mirrors.seafoam-labs.org/seafoam-labs/default.asc"
SEAFOAM_FINGERPRINT = "BB62CD2725FD8E25558F900A84F94F672976872C"
SEAFOAM_BLOCK = ("\n[seafoam-labs]\nSigLevel = Required DatabaseOptional\n"
                 "Server = https://mirrors.seafoam-labs.org/seafoam-labs/$arch\n")
PACMAN_CONF = Path("/etc/pacman.conf")
PACMAN_BACKUP = Path("/etc/pacman.conf.gameopti-backup")
ZIG = {"url": "https://ziglang.org/download/0.17.1/zig-x86_64-linux-0.17.1.tar.xz",
       "sha256": "3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a", "size": 57411036}
WAYLAND_PROTOCOLS = {"url": "https://gitlab.freedesktop.org/wayland/wayland-protocols/-/releases/1.50/downloads/"
                            "wayland-protocols-1.50.tar.xz",
                     "sha256": "4460c20cfcf68b994a5ee206ed15fc19ad312f16c96075186e83b0e3f4aa48a5", "size": None}
FEDORA_PACKAGES = (
    "git", "curl", "patch", "tar", "gzip", "xz", "gcc", "gcc-c++", "clang", "llvm", "lld", "binutils", "meson",
    "ninja-build", "pkgconf-pkg-config", "scdoc", "glslang", "glslc", "hwdata", "python3", "jq", "diffutils",
    "findutils", "file", "libasan", "libubsan",
    "pkgconfig(wayland-protocols) >= 1.49", "pkgconfig(wayland-server)", "pkgconfig(wayland-client)",
    "pkgconfig(wayland-scanner)", "pkgconfig(xkbcommon)", "pkgconfig(libinput)", "pkgconfig(libevdev)",
    "pkgconfig(pixman-1)", "pkgconfig(libdrm)", "pkgconfig(gbm)", "pkgconfig(egl)", "pkgconfig(glesv2)",
    "pkgconfig(libudev)", "pkgconfig(libseat)", "pkgconfig(libdisplay-info)", "pkgconfig(libliftoff)",
    "pkgconfig(lcms2)", "pkgconfig(vulkan)", "pkgconfig(hwdata)", "pkgconfig(xwayland)", "pkgconfig(xcb)",
    "pkgconfig(xcb-composite)", "pkgconfig(xcb-ewmh)", "pkgconfig(xcb-icccm)", "pkgconfig(xcb-render)",
    "pkgconfig(xcb-res)", "pkgconfig(xcb-xfixes)", "pkgconfig(xcb-errors)", "pkgconfig(xcb-renderutil)",
    "pkgconfig(xcb-dri3)", "pkgconfig(xcb-present)", "pkgconfig(xcb-shm)", "pkgconfig(xcb-xinput)",
    "pkgconfig(libsystemd)", "pkgconfig(libpipewire-0.3)", "pkgconfig(libpng)", "pkgconfig(freetype2)",
    "pkgconfig(fontconfig)", "pkgconfig(inih)", "xorg-x11-server-Xwayland")
ARCH_PACKAGES = (
    "base-devel", "git", "curl", "patch", "clang", "llvm", "lld", "meson", "ninja", "pkgconf", "scdoc",
    "shaderc", "glslang", "hwdata", "python", "jq", "wayland", "wayland-protocols", "libxkbcommon",
    "libinput", "libevdev", "pixman", "libdrm", "mesa", "libglvnd", "libdecor", "systemd-libs", "seatd",
    "libdisplay-info", "libliftoff", "lcms2", "vulkan-icd-loader", "vulkan-headers", "xorg-xwayland",
    "libxcb", "xcb-util-errors", "xcb-util-wm", "xcb-util-renderutil", "pipewire", "libpng", "freetype2",
    "fontconfig", "libinih")
DEBIAN_PACKAGES = (
    "git", "curl", "patch", "tar", "xz-utils", "build-essential", "clang", "llvm", "lld", "meson", "ninja-build",
    "pkgconf", "scdoc", "glslang-tools", "glslc", "hwdata", "python3", "libwayland-dev", "libwayland-bin", "wayland-protocols",
    "libxkbcommon-dev", "libinput-dev", "libevdev-dev", "libpixman-1-dev", "libdrm-dev", "libgbm-dev",
    "libegl-dev", "libgles-dev", "libudev-dev", "libseat-dev", "libdisplay-info-dev", "libliftoff-dev",
    "liblcms2-dev", "libvulkan-dev", "libsystemd-dev", "libpipewire-0.3-dev", "libxcb1-dev",
    "libxcb-composite0-dev", "libxcb-ewmh-dev", "libxcb-icccm4-dev", "libxcb-render0-dev", "libxcb-res0-dev",
    "libxcb-xfixes0-dev", "libxcb-errors-dev", "libxcb-render-util0-dev", "libxcb-dri3-dev",
    "libxcb-present-dev", "libxcb-shm0-dev", "libxcb-xinput-dev", "xwayland", "libpng-dev", "libfreetype-dev",
    "libfontconfig-dev", "libinih-dev", "jq", "diffutils", "file")
# wlroots 0.20.2 meson.build minimums; wayland-protocols < 1.49 is built privately.
DEBIAN_MINIMUMS = {"libdrm-dev": "2.4.129", "libxkbcommon-dev": "1.8.0", "libpixman-1-dev": "0.43.0",
                   "libinput-dev": "1.19.0", "libdisplay-info-dev": "0.2.0", "libliftoff-dev": "0.4.0",
                   "libseat-dev": "0.2.0", "libvulkan-dev": "1.2.182", "libgbm-dev": "21.1", "meson": "1.3",
                   "wayland-protocols": "1.47"}
INSTALL_URL = "https://github.com/Seafoam-Labs/Aqueous#installation"


def home():
    return Path(os.environ.get("HOME") or Path.home())


def install_root():
    return home() / ".local/share/game-optimization-linux/aqueous"


def build_root():
    return home() / ".cache/game-optimization-linux/aqueous-build"


def command(argv, *, env=None, timeout=60):
    return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout, check=False)


def aqueous_version(binary, run=command):
    try:
        result = run([str(binary), "-version"])
    except (OSError, subprocess.SubprocessError):
        return ""
    text = (result.stdout or result.stderr).strip()
    return text.split()[1] if result.returncode == 0 and text.startswith("aqueous ") and len(text.split()) > 1 else ""


has_window_patch = aqueous.has_window_patch


def _installed_details(selected):
    path = selected.get("path")
    if not path:
        return None
    version = selected["version"]
    return {"path": path, "version": version, "variant": selected["variant"], "selectedId": selected["id"],
            "patchApplied": selected["patchApplied"], "probeError": "" if version else f"Cannot verify {path} -version"}


def installed(run=command):
    return _installed_details(aqueous.selected_info())


def apt_candidate(package, run=command):
    try:
        result = run(["apt-cache", "policy", package], env={**os.environ, "LANG": "C", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return ""
    match = re.search(r"^\s*Candidate:\s*(\S+)", result.stdout, re.M)
    return "" if not match or match[1] == "(none)" else match[1]


def debian_blockers(run=command):
    blockers, private_protocols = [], False
    for package, minimum in DEBIAN_MINIMUMS.items():
        candidate = apt_candidate(package, run)
        if not host_distro.version_at_least(candidate, minimum):
            blockers.append(f"{package} {candidate or 'not available'} (needs {minimum})")
        elif package == "wayland-protocols" and not host_distro.version_at_least(candidate, "1.49"):
            private_protocols = True
    return blockers, private_protocols


def unsupported(distro, reason):
    return {"method": "unsupported", "distribution": distro, "reason": reason, "steps": [], "changes": [],
            "packages": [], "link": INSTALL_URL}


def source_plan(distro, manager, packages, private_protocols=False):
    steps = [*([f"Install the build tools and libraries with {manager}"] if packages else []),
             "Download Zig 0.17.1 from ziglang.org and check its SHA-256",
             *(["Build wayland-protocols 1.50 for this build only"] if private_protocols else []),
             f"Download Aqueous {VERSION} source (commit {COMMIT[:12]}) and build it",
             f"Install it for your user in {install_root() / VERSION}"]
    changes = [f"{manager} installs {len(packages)} build packages (listed below)"] if packages else []
    changes.append(f"Files are added under {install_root()} and {build_root()}")
    return {"method": "source", "distribution": distro, "manager": manager, "packages": list(packages),
            "reason": f"GameOpti builds Aqueous {VERSION} with nested Wayland changes. This takes several minutes.",
            "steps": steps, "changes": changes}


def plan(run=command, distro=None, cpuinfo=None):
    distro = distro or host_distro.detect({})
    versions = aqueous.available_versions()
    selected = next((item for item in versions if item["selected"]), {})
    current = _installed_details(selected) or {}
    target = next((item for item in versions if item["id"] == f"private:{VERSION}"
                   and item["version"] == VERSION and item["patchApplied"]), None)
    result = installation_plan(current, run, distro, cpuinfo)
    if target:
        result = {"method": "installed", "distribution": distro, "reason": f"Aqueous {VERSION} + patch GameOpti is installed.",
                  "steps": [], "changes": [], "packages": []}
    return {**result, **current, "versions": versions, "availableVersion": VERSION,
            "current": bool(target and selected == target), "removable": bool(target),
            "canUpdate": bool(current and result["method"] == "source"),
            "targetPath": str(install_root() / VERSION / "bin/aqueous")}


def installation_plan(current, run, distro, cpuinfo):
    if distro["machine"] != "x86_64":
        return unsupported(distro, f"GameOpti installs Aqueous only on x86_64; this system is {distro['machine']}.")
    family = distro["family"]
    if family == "arch":
        try:
            dependencies_ready = run(["pacman", "-Q", *ARCH_PACKAGES]).returncode == 0
        except (OSError, subprocess.SubprocessError):
            dependencies_ready = False
        return source_plan(distro, "pacman", () if dependencies_ready else ARCH_PACKAGES)
    if family == "fedora":
        if distro["atomic"]:
            return unsupported(distro, f"{distro['name']} is image based. GameOpti does not layer build tools "
                                       "with rpm-ostree.")
        return source_plan(distro, "dnf", FEDORA_PACKAGES)
    if family == "debian":
        blockers, private_protocols = debian_blockers(run)
        if blockers:
            return unsupported(distro, f"{distro['name']} packages are too old to build Aqueous {VERSION}: "
                                       + ", ".join(blockers) + ".")
        return source_plan(distro, "apt", DEBIAN_PACKAGES, private_protocols)
    return unsupported(distro, f"GameOpti cannot install Aqueous on {distro['name'] or 'this system'}. "
                               f"See {INSTALL_URL}.")


# Root verbs ---------------------------------------------------------------

def require_root():
    if os.getuid() != 0 or not os.environ.get("PKEXEC_UID", "").isdigit() or os.environ["PKEXEC_UID"] == "0":
        raise ValueError("Use standard Polkit authorization (pkexec) from a normal user")


def run_logged(argv, *, env=None):
    print("$ " + " ".join(argv), flush=True)
    result = subprocess.run(argv, env=env, check=False)
    if result.returncode:
        raise ValueError(f"{argv[0]} failed with exit status {result.returncode}")


def fingerprint_matches(key, expected, run=command):
    with tempfile.TemporaryDirectory(prefix="gameopti-gpg-") as directory:
        path = Path(directory) / "key.asc"
        path.write_bytes(key)
        result = run(["gpg", "--homedir", directory, "--batch", "--show-keys", "--with-colons", str(path)])
    records = [line.split(":") for line in result.stdout.splitlines()]
    primary = [fields[9] for previous, fields in zip(records, records[1:])
               if previous[0] == "pub" and fields[0] == "fpr" and len(fields) > 9]
    return result.returncode == 0 and primary == [expected]


def download(url, limit):
    with urlopen(url, timeout=60) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError(f"{url} was redirected away from HTTPS")
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"{url} has an unexpected size")
    return data


def add_seafoam_repository(conf=PACMAN_CONF, backup=PACMAN_BACKUP):
    text = conf.read_text()
    if re.search(r"(?m)^\s*\[seafoam-labs\]\s*$", text):
        return False
    if not backup.exists():
        shutil.copy2(conf, backup)
    temporary = conf.with_name(conf.name + ".gameopti.tmp")
    temporary.write_text(text.rstrip("\n") + "\n" + SEAFOAM_BLOCK)
    os.chmod(temporary, conf.stat().st_mode & 0o7777)
    temporary.replace(conf)
    return True


def arch_install():
    require_root()
    distro = host_distro.detect({})
    if distro["family"] != "arch" or distro["machine"] != "x86_64":
        raise ValueError("The Seafoam Labs repository is only for x86_64 Arch-based systems")
    key = download(SEAFOAM_KEY_URL, 65536)
    if not fingerprint_matches(key, SEAFOAM_FINGERPRINT):
        raise ValueError(f"The Seafoam Labs key does not have fingerprint {SEAFOAM_FINGERPRINT}; nothing was changed")
    with tempfile.NamedTemporaryFile(prefix="seafoam-", suffix=".asc") as handle:
        handle.write(key); handle.flush()
        run_logged(["pacman-key", "--add", handle.name])
    run_logged(["pacman-key", "--lsign-key", SEAFOAM_FINGERPRINT])
    print("Added [seafoam-labs] to /etc/pacman.conf" if add_seafoam_repository()
          else "[seafoam-labs] is already in /etc/pacman.conf", flush=True)
    run_logged(["pacman", "-Syu", "--needed", "--noconfirm", "aqueous-core"])
    return {"installed": True}


def arch_deps():
    require_root()
    if host_distro.detect({})["family"] != "arch":
        raise ValueError("Build dependencies are installed with pacman only on Arch-based systems")
    argv = ["pacman", "-S", "--needed", "--noconfirm", *ARCH_PACKAGES]
    print("$ " + " ".join(argv), flush=True)
    http_404 = re.compile(r"^error: failed retrieving file '([^']+\.pkg\.tar\.[^']+)' from .+?"
                          r"The requested URL returned error: 404\b")
    missing = set()
    with subprocess.Popen(argv, env={**os.environ, "LC_ALL": "C"}, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            match = http_404.match(line)
            if match:
                missing.add(match[1])
        code = process.wait()
    if code:
        return {"error": f"pacman failed with exit status {code}", "pacmanHttp404Files": sorted(missing)}
    return {"installed": True}


def fedora_deps():
    require_root()
    distro = host_distro.detect({})
    if distro["family"] != "fedora" or distro["atomic"]:
        raise ValueError("Build dependencies are installed with dnf only on non-atomic Fedora systems")
    run_logged(["dnf", "install", "-y", *FEDORA_PACKAGES])
    return {"installed": True}


def debian_deps():
    require_root()
    if host_distro.detect({})["family"] != "debian":
        raise ValueError("Build dependencies are installed with apt only on Debian-based systems")
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    run_logged(["apt-get", "update"], env=env)
    run_logged(["apt-get", "install", "-y", *DEBIAN_PACKAGES], env=env)
    return {"installed": True}


# Source build (login user) --------------------------------------------------

class Builder:
    def __init__(self, root=None, prefix=None, run=None, fetch=None):
        self.root = Path(root or build_root())
        self.prefix = Path(prefix or install_root() / VERSION)
        self.run = run or self._run
        self.fetch = fetch or self._fetch
        self.child = None

    def _run(self, argv, *, cwd=None, env=None):
        print("$ " + " ".join(str(value) for value in argv), flush=True)
        self.child = subprocess.Popen([str(value) for value in argv], cwd=cwd, env=env, start_new_session=True)
        try:
            code = self.child.wait()
        finally:
            self.child = None
        if code:
            raise ValueError(f"{Path(str(argv[0])).name} failed with exit status {code}")

    def _fetch(self, url, target, sha256, size):
        digest, received = hashlib.sha256(), 0
        with urlopen(url, timeout=60) as response, open(target, "wb") as stream:
            if not response.geturl().startswith("https://"):
                raise ValueError(f"{url} was redirected away from HTTPS")
            while block := response.read(1 << 20):
                received += len(block)
                if size and received > size:
                    raise ValueError(f"{url} is larger than expected")
                digest.update(block); stream.write(block)
        if (size and received != size) or digest.hexdigest() != sha256:
            raise ValueError(f"{Path(target).name} failed SHA-256 verification")

    def stop(self, *_):
        if self.child and self.child.poll() is None:
            os.killpg(self.child.pid, signal.SIGTERM)
        raise KeyboardInterrupt

    def archive(self, item, name):
        target = self.root / "downloads" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != item["sha256"]:
            self.fetch(item["url"], target, item["sha256"], item["size"])
        return target

    def extract(self, archive, name):
        destination = self.root / name
        shutil.rmtree(destination, ignore_errors=True)
        with tarfile.open(archive) as bundle:
            top = {Path(member.name).parts[0] for member in bundle.getmembers() if member.name}
            if len(top) != 1:
                raise ValueError(f"{archive.name} has an unexpected layout")
            unpacked = self.root / top.pop()
            shutil.rmtree(unpacked, ignore_errors=True)
            bundle.extractall(self.root, filter="data")
        unpacked.rename(destination)
        return destination

    def protocols_ok(self):
        try:
            result = command(["pkg-config", "--modversion", "wayland-protocols"])
        except OSError:
            return False
        return result.returncode == 0 and host_distro.version_at_least(result.stdout.strip(), "1.49")

    def build(self):
        print("== phase: zig", flush=True)
        self.root.mkdir(parents=True, exist_ok=True)
        zig = self.root / "zig-0.17.1"
        if not (zig / "zig").is_file():
            self.extract(self.archive(ZIG, "zig-x86_64-linux-0.17.1.tar.xz"), "zig-0.17.1")
        env = {**os.environ, "PATH": f"{zig}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
        pkgconfig = []
        if not self.protocols_ok():
            print("== phase: wayland-protocols", flush=True)
            source = self.extract(self.archive(WAYLAND_PROTOCOLS, "wayland-protocols-1.50.tar.xz"), "wayland-protocols")
            private = self.root / "wayland-protocols-prefix"
            self.run(["meson", "setup", source / "build", source, f"--prefix={private}", "-Dtests=false"], env=env)
            self.run(["meson", "install", "-C", source / "build"], env=env)
            pkgconfig.append(str(private / "share/pkgconfig"))
        print("== phase: source", flush=True)
        checkout = self.root / "source"
        shutil.rmtree(checkout, ignore_errors=True)
        self.run(["git", "clone", "--depth", "1", "--branch", f"v{VERSION}", REPOSITORY, checkout], env=env)
        head = command(["git", "-C", str(checkout), "rev-parse", "HEAD"]).stdout.strip()
        if head != COMMIT:
            raise ValueError(f"Aqueous v{VERSION} resolved to {head or 'nothing'}, expected {COMMIT}")
        if hashlib.sha256(EFFECTS_PATCH + WINDOW_PATCH).hexdigest() != GAMEOPTI_PATCH_SHA256:
            raise ValueError("The embedded Aqueous patches failed their SHA-256 check")
        print("== phase: gameopti-patch", flush=True)
        effects = self.root / "gameopti-aqueous-effects.patch"
        effects.write_bytes(EFFECTS_PATCH)
        self.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", effects], cwd=checkout, env=env)
        compositor = checkout / "compositor"
        nested = "patches/wlroots/gameopti-outer-window-pointer.patch"
        (compositor / nested).parent.mkdir(parents=True, exist_ok=True)
        (compositor / nested).write_bytes(WINDOW_PATCH)
        build_script = compositor / "scripts/build-wlroots-render-hook.sh"
        script = build_script.read_text(encoding="utf-8")
        if script.count("patch_files=(\n") != 1:
            raise ValueError("Cannot locate the pinned Aqueous wlroots patch list")
        # Apply after Aqueous's own patches against the same pinned wlroots archive.
        end = script.index("\n)", script.index("patch_files=(\n"))
        build_script.write_text(script[:end] + f'\n    "$here/{nested}"' + script[end:], encoding="utf-8")
        print("== phase: wlroots", flush=True)
        env["PKG_CONFIG_PATH"] = ":".join([*pkgconfig, *filter(None, [os.environ.get("PKG_CONFIG_PATH")])])
        env["AQUEOUS_WLROOTS_CACHE_DIR"] = str(self.root / "downloads")
        # libinput 1.31 adds switch kinds this wlroots version already ignores.
        wlroots_env = {**env, "CFLAGS": f"{env.get('CFLAGS', '')} -Wno-error=switch".strip()}
        self.run(["bash", compositor / "scripts/build-wlroots-render-hook.sh"], cwd=compositor, env=wlroots_env)
        print("== phase: compositor", flush=True)
        staging = self.prefix.with_name(self.prefix.name + ".staging")
        shutil.rmtree(staging, ignore_errors=True)
        env["PKG_CONFIG_PATH"] = ":".join(filter(None, [str(compositor / ".deps/wlroots-render-hook/lib/pkgconfig"), env["PKG_CONFIG_PATH"]]))
        try:
            self.run([zig / "zig", "build", "-Doptimize=safe", "-Dxwayland", "-Dllvm", f"-Dversion-string={VERSION}",
                      "--prefix", staging], cwd=compositor, env=env)
            version = aqueous_version(staging / "bin/aqueous")
            if version != VERSION:
                raise ValueError(f"The built compositor reports version {version or 'nothing'}, expected {VERSION}")
            if not has_window_patch(staging):
                raise ValueError("The installed wlroots library has no nested Wayland patch marker")
            (staging / "installed.json").write_text(json.dumps(
                {"version": VERSION, "commit": COMMIT, "method": "source",
                 "gameoptiPatch": "nested-wayland-and-effects", "gameoptiPatchSha256": GAMEOPTI_PATCH_SHA256}, indent=2) + "\n")
            print("== phase: install", flush=True)
            self.activate(staging)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(checkout, ignore_errors=True)
        return {"installed": True, "version": VERSION, "path": str(self.prefix / "bin/aqueous")}

    def activate(self, staging):
        old = self.prefix.with_name(self.prefix.name + ".old")
        if self.prefix.is_symlink() or old.exists() or old.is_symlink():
            raise ValueError(f"Check the existing installation and backup: {self.prefix}, {old}")
        try:
            if self.prefix.exists():
                self.prefix.rename(old)
            staging.rename(self.prefix)
            if (aqueous_version(self.prefix / "bin/aqueous") != VERSION or not has_window_patch(self.prefix)):
                raise ValueError(f"Cannot verify the GameOpti build at {self.prefix}")
        except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt):
            if not staging.exists() and self.prefix.exists():
                self.prefix.rename(staging)
            if old.exists():
                old.rename(self.prefix)
            raise
        shutil.rmtree(old, ignore_errors=True)


def remove():
    root = install_root()
    if root.is_symlink():
        raise ValueError(f"{root} is a symlink; remove it manually")
    shutil.rmtree(root, ignore_errors=True)
    return {"removed": True}


def versions():
    values = aqueous.available_versions()
    return {"versions": values, "selected": next((item for item in values if item["selected"]), {})}


def select(identifier):
    return {"selected": aqueous.select_version(identifier)}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or len(args) > 2:
        raise ValueError("Expected one verb")
    verb = args[0]
    if verb == "build":
        builder = Builder()
        signal.signal(signal.SIGTERM, builder.stop)
        signal.signal(signal.SIGINT, builder.stop)
        builder.root.mkdir(parents=True, exist_ok=True)
        with (builder.root / "build.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("An Aqueous build is already running") from None
            result = builder.build()
    else:
        verbs = {"plan": plan, "remove": remove, "versions": versions, "arch-install": arch_install,
                 "arch-deps": arch_deps, "fedora-deps": fedora_deps, "debian-deps": debian_deps}
        if verb == "select":
            if len(args) != 2:
                raise ValueError("Expected an Aqueous version")
            result = select(args[1])
            print("RESULT " + json.dumps(result), flush=True)
            return 0
        if verb not in verbs:
            raise ValueError(f"Unknown verb {verb}")
        result = verbs[verb]()
    print("RESULT " + json.dumps(result), flush=True)
    return int(bool(result.get("error")))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("RESULT " + json.dumps({"error": "Cancelled"}), flush=True)
        sys.exit(130)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        print("RESULT " + json.dumps({"error": str(error)}), flush=True)
        sys.exit(1)
