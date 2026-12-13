"""Aqueous installation on the host (stdlib only; copied next to host_distro.py).

Verbs: plan, build, remove (login user); arch-install, fedora-deps, debian-deps (root via pkexec).
Root verbs take nothing from the caller but the verb: package lists, URLs and keys are pinned here.
"""
from __future__ import annotations

import fcntl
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
except ImportError:
    import host_distro

VERSION = "1.4.1"
REPOSITORY = "https://github.com/Seafoam-Labs/Aqueous.git"
COMMIT = "6a61ecf347c1838ec468299f51145f8a68d67aca"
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
DEBIAN_PACKAGES = (
    "git", "curl", "patch", "tar", "xz-utils", "build-essential", "clang", "llvm", "lld", "meson", "ninja-build",
    "pkgconf", "scdoc", "glslang-tools", "glslc", "hwdata", "python3", "libwayland-dev", "wayland-protocols",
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


def installed(run=command):
    if __package__:
        from . import aqueous
    else:
        import aqueous
    path = aqueous.executable()
    if not path:
        return None
    version = aqueous_version(path, run)
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        version = ""
    return {"path": path, "version": version, "removable": Path(path).is_relative_to(install_root()),
            "probeError": "" if version else f"Cannot verify {path} -version"}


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
    steps = [f"Install the build tools and libraries with {manager}",
             "Download Zig 0.17.1 from ziglang.org and check its SHA-256",
             *(["Build wayland-protocols 1.50 for this build only"] if private_protocols else []),
             f"Download Aqueous {VERSION} source (commit {COMMIT[:12]}) and build it",
             f"Install it for your user in {install_root() / VERSION}"]
    return {"method": "source", "distribution": distro, "manager": manager, "packages": list(packages),
            "reason": f"No {distro['name']} package exists, so GameOpti builds Aqueous {VERSION} from source. "
                      "This takes several minutes.",
            "steps": steps, "changes": [f"{manager} installs {len(packages)} build packages (listed below)",
                                        f"Files are added under {install_root()} and {build_root()}"]}


def plan(run=command, distro=None, cpuinfo=None):
    distro = distro or host_distro.detect({})
    current = installed(run) or {}
    result = installation_plan(current, run, distro, cpuinfo)
    active = current.get("version", "")
    return {**result, **current, "availableVersion": VERSION, "current": active == VERSION,
            "canUpdate": bool(current and result["method"] == "source"),
            "targetPath": str(install_root() / VERSION / "bin/aqueous")}


def installation_plan(current, run, distro, cpuinfo):
    if current and host_distro.version_at_least(current["version"], VERSION):
        return {"method": "installed", "distribution": distro, "reason": f"Aqueous {current['version']} is installed.",
                "steps": [], "changes": [], "packages": [], **current}
    if distro["machine"] != "x86_64":
        return unsupported(distro, f"GameOpti installs Aqueous only on x86_64; this system is {distro['machine']}.")
    family = distro["family"]
    if family == "arch":
        if not host_distro.x86_64_v3_supported(cpuinfo):
            return unsupported(distro, "The Seafoam Labs packages need an x86-64-v3 CPU (AVX2); this CPU lacks it.")
        try:
            old = run(["pacman", "-Q", "aqueous"])
        except (OSError, subprocess.SubprocessError):
            old = None
        if old is not None and old.returncode == 0:
            return unsupported(distro, f"The old package {old.stdout.strip()} conflicts with aqueous-core. "
                                       "Remove it first (sudo pacman -R aqueous), then try again.")
        return {"method": "pacman-repo", "distribution": distro, "packages": ["aqueous-core"],
                "reason": f"Aqueous {VERSION} is published in the official Seafoam Labs pacman repository.",
                "steps": ["Import and locally sign the Seafoam Labs key", "Add the repository to /etc/pacman.conf",
                          "Install aqueous-core with pacman"],
                "changes": [f"Imports key {SEAFOAM_FINGERPRINT} into the pacman keyring and signs it locally",
                            f"Appends [seafoam-labs] to {PACMAN_CONF} (backup: {PACMAN_BACKUP})",
                            "Runs pacman -Syu --needed aqueous-core. Syncing a new repository on Arch means "
                            "upgrading the system too, so other packages may be updated."]}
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
        compositor = checkout / "compositor"
        print("== phase: wlroots", flush=True)
        env["PKG_CONFIG_PATH"] = ":".join([*pkgconfig, *filter(None, [os.environ.get("PKG_CONFIG_PATH")])])
        env["AQUEOUS_WLROOTS_CACHE_DIR"] = str(self.root / "downloads")
        self.run(["bash", compositor / "scripts/build-wlroots-render-hook.sh"], cwd=compositor, env=env)
        print("== phase: compositor", flush=True)
        staging = self.prefix.with_name(self.prefix.name + ".staging")
        shutil.rmtree(staging, ignore_errors=True)
        env["PKG_CONFIG_PATH"] = ":".join([str(compositor / ".deps/wlroots-render-hook/lib/pkgconfig"), *pkgconfig])
        try:
            self.run([zig / "zig", "build", "-Doptimize=safe", "-Dxwayland", "-Dllvm", f"-Dversion-string={VERSION}",
                      "--prefix", staging], cwd=compositor, env=env)
            version = aqueous_version(staging / "bin/aqueous")
            if version != VERSION:
                raise ValueError(f"The built compositor reports version {version or 'nothing'}, expected {VERSION}")
            (staging / "installed.json").write_text(json.dumps(
                {"version": VERSION, "commit": COMMIT, "method": "source"}, indent=2) + "\n")
            print("== phase: install", flush=True)
            self.activate(staging)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(checkout, ignore_errors=True)
        return {"installed": True, "version": VERSION, "path": str(self.prefix / "bin/aqueous")}

    def activate(self, staging):
        target = self.prefix / "bin/aqueous"
        old = self.prefix.with_name(self.prefix.name + ".old")
        if self.prefix.is_symlink() or old.exists() or old.is_symlink():
            raise ValueError(f"Check the existing installation and backup: {self.prefix}, {old}")
        try:
            if self.prefix.exists():
                self.prefix.rename(old)
            staging.rename(self.prefix)
            if self.prefix == install_root() / VERSION:
                selected = installed() or {}
                if selected.get("path") != str(target) or selected.get("version") != VERSION:
                    raise ValueError(selected.get("probeError") or
                                     f"Runner selected {selected.get('path')} ({selected.get('version')}), expected {target} ({VERSION})")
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


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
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
        verbs = {"plan": plan, "remove": remove, "arch-install": arch_install,
                 "fedora-deps": fedora_deps, "debian-deps": debian_deps}
        if verb not in verbs:
            raise ValueError(f"Unknown verb {verb}")
        result = verbs[verb]()
    print("RESULT " + json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("RESULT " + json.dumps({"error": "Cancelled"}), flush=True)
        sys.exit(130)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        print("RESULT " + json.dumps({"error": str(error)}), flush=True)
        sys.exit(1)
