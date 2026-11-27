"""Host distribution detection. Stdlib-only so host bridges can import it as a sibling file."""
import os
import platform
import re
import subprocess

FLATPAK_OS_RELEASE = ("/run/host/os-release", "/run/host/etc/os-release", "/run/host/usr/lib/os-release")
NATIVE_OS_RELEASE = ("/etc/os-release", "/usr/lib/os-release")
OSTREE_BOOTED = "/run/ostree-booted"
FAMILY_IDS = {
    "arch": {"arch", "cachyos", "endeavouros", "manjaro", "garuda", "artix"},
    "fedora": {"fedora", "nobara", "ultramarine", "bazzite"},
    "debian": {"debian", "ubuntu", "linuxmint", "pop", "zorin", "elementary"},
}
FAMILY_LIKE = (("arch", {"arch"}), ("fedora", {"fedora"}), ("debian", {"debian", "ubuntu"}))
ATOMIC_VARIANTS = {"silverblue", "kinoite", "sericea", "onyx", "atomic", "cosmic-atomic", "iot", "coreos"}
ATOMIC_IDS = {"bazzite", "aurora", "bluefin"}
X86_64_V3_FLAGS = {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"}


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(r'\\([\\"$`])', r"\1", value[1:-1])
    return value


def parse_os_release(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            values[key] = _unquote(value)
    return values


def read_os_release(environ=os.environ):
    paths = FLATPAK_OS_RELEASE if environ.get("FLATPAK_ID") else NATIVE_OS_RELEASE
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                return parse_os_release(handle.read())
        except (OSError, UnicodeDecodeError):
            continue
    where = "Flatpak host " if environ.get("FLATPAK_ID") else ""
    raise ValueError(f"Cannot read {where}os-release from {', '.join(paths)}")


def classify(values, *, ostree=False, machine=platform.machine()):
    distro_id = values.get("ID", "").lower()
    id_like = values.get("ID_LIKE", "").lower().split()
    variant = values.get("VARIANT_ID", "").lower()
    family = next((name for name, ids in FAMILY_IDS.items() if distro_id in ids), None)
    family = family or next((name for name, likes in FAMILY_LIKE if likes & set(id_like)), "unknown")
    return {
        "id": distro_id, "idLike": id_like,
        "name": values.get("PRETTY_NAME") or values.get("NAME") or distro_id,
        "versionId": values.get("VERSION_ID", ""), "variantId": variant, "family": family,
        "atomic": bool(ostree or variant in ATOMIC_VARIANTS or distro_id in ATOMIC_IDS),
        "machine": machine,
    }


def ostree_booted(environ=os.environ, run=subprocess.run):
    if not environ.get("FLATPAK_ID"):
        return os.path.exists(OSTREE_BOOTED)
    try:
        result = run(["flatpak-spawn", "--host", "test", "-e", "/run/ostree-booted"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def detect(environ=os.environ):
    return classify(read_os_release(environ), ostree=ostree_booted(environ))


def x86_64_v3_supported(cpuinfo=None):
    if cpuinfo is None:
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as handle:
                cpuinfo = handle.read()
        except OSError:
            return False
    for line in cpuinfo.splitlines():
        key, _, flags = line.partition(":")
        if key.strip() == "flags":
            return X86_64_V3_FLAGS <= set(flags.split())
    return False


def _numeric(value):
    match = re.match(r"\d+(?:\.\d+)*", re.sub(r"^\d+:", "", (value or "").strip()))
    return [int(part) for part in match.group().split(".")] if match else None


def version_at_least(value, minimum):
    current, wanted = _numeric(value), _numeric(minimum)
    if current is None or wanted is None:
        return False
    width = max(len(current), len(wanted))
    return current + [0] * (width - len(current)) >= wanted + [0] * (width - len(wanted))
