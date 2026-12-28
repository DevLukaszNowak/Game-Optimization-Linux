import fcntl
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile

from PIL import Image, ImageDraw

from . import texture_remaster
from .remaster_text import say
from .texture_remaster import RemasterError, sha256

SAMPLES = {
    "quake": ("e1m1", "sfloor4_2", "Posadzka na mapie E1M1 (The Slipgate Complex)."),
    "librequake": ("lq_e0m1", "may_rck1_3", "Skały na mapie LQ_E0M1 (Baseless Base Banter)."),
}
PAK_ENTRY = struct.Struct("<56sII")
MIP_TEXTURE = struct.Struct("<16s6I")
JOURNAL = "quake-mod.json"


def _archives(root):
    base = root / "id1"
    if base.is_symlink() or not (base / "pak1.pak").is_file():
        raise RemasterError("Wybierz katalog wydania z id1/pak0.pak i id1/pak1.pak. Quake shareware pomija luźne tekstury.")
    archives = []
    for index in range(100):
        pak = base / f"pak{index}.pak"
        if not pak.is_file():
            break
        if pak.is_symlink():
            raise RemasterError(f"Archiwum {pak.name} jest dowiązaniem.")
        archives.append(pak)
    if len(archives) < 2:
        raise RemasterError("Nie znaleziono kompletu archiwów id1/pak0.pak i id1/pak1.pak.")
    return list(reversed(archives))


def _entries(pak):
    with pak.open("rb") as source:
        header = source.read(12)
        if len(header) != 12:
            raise RemasterError(f"Niekompletny nagłówek w {pak.name}.")
        magic, offset, length = struct.unpack("<4sII", header)
        size = os.fstat(source.fileno()).st_size
        if magic != b"PACK" or offset < 12 or offset + length > size or length % PAK_ENTRY.size or length > 4_000_000:
            raise RemasterError(f"Nieobsługiwany indeks archiwum {pak.name}.")
        source.seek(offset)
        directory = source.read(length)
    if len(directory) != length:
        raise RemasterError(f"Niekompletny indeks archiwum {pak.name}.")
    return {name.split(b"\0", 1)[0]: (start, count) for name, start, count in PAK_ENTRY.iter_unpack(directory)}


def _read(index, name, maximum):
    path = name.encode("ascii")
    for pak, entries in index:
        if path not in entries:
            continue
        offset, length = entries[path]
        with pak.open("rb") as source:
            if offset < 12 or length > maximum or offset + length > os.fstat(source.fileno()).st_size:
                raise RemasterError(f"Nieobsługiwany rozmiar {name} w {pak.name}.")
            source.seek(offset)
            data = source.read(length)
        if len(data) != length:
            raise RemasterError(f"Niekompletny zasób {name} w {pak.name}.")
        return pak.name, data
    raise RemasterError(f"Nie znaleziono {name} w archiwach id1.")


def _texture(bsp, name, palette):
    if len(bsp) < 124 or bsp[:4] != b"\x1d\x00\x00\x00" or len(palette) != 768:
        raise RemasterError("Próbka wymaga BSP w wersji 29 i palety Quake.")
    offset, length = struct.unpack_from("<II", bsp, 20)
    if offset < 124 or length < 4 or offset + length > len(bsp):
        raise RemasterError("Mapa BSP ma niepełną tablicę tekstur.")
    block = memoryview(bsp)[offset:offset + length]
    count, = struct.unpack_from("<I", block)
    end = 4 + 4 * count
    if end > len(block):
        raise RemasterError("Mapa BSP ma niepełną tablicę tekstur.")
    for (start,) in struct.iter_unpack("<i", block[4:end]):
        if not end <= start <= len(block) - MIP_TEXTURE.size:
            continue
        label, width, height, top, *_ = MIP_TEXTURE.unpack_from(block, start)
        if label.split(b"\0", 1)[0] != name.encode("ascii"):
            continue
        if not (1 <= width <= 1024 and 1 <= height <= 1024 and top >= MIP_TEXTURE.size
                and start + top + width * height <= len(block)):
            break
        pixels = bytes(block[start + top:start + top + width * height])
        if max(pixels) >= 224:
            raise RemasterError("Tekstura zawiera piksele fullbright. Próbka obsługuje zwykłe tekstury koloru.")
        image = Image.frombytes("P", (width, height), pixels)
        image.putpalette(palette)
        return image.convert("RGB")
    raise RemasterError(f"Mapa nie zawiera obsługiwanej tekstury {name}.")


def _target(root, adapter):
    map_name, texture, _ = SAMPLES[adapter]
    return root / "id1" / "textures" / map_name / f"{texture}.tga"


def _override(root, adapter, index):
    target = _target(root, adapter)
    if any(path.is_symlink() for path in (target.parent, target.parent.parent, target)):
        raise RemasterError("Katalog lub plik tekstur jest dowiązaniem.")
    candidates = (target, target.with_suffix(".pcx"),
                  target.parent.parent / target.name, target.parent.parent / f"{target.stem}.pcx")
    for candidate in candidates:
        relative = candidate.relative_to(root / "id1").as_posix()
        if candidate.exists() or candidate.is_symlink() or any(relative.encode("ascii") in entries for _, entries in index):
            return f"Istnieje już zamiennik {relative}. Zachowano jego zawartość."
    return ""


def inspect(root, workdir, adapter):
    _archives(root)
    map_name, texture, hint = SAMPLES[adapter]
    return {"edition": "LibreQuake" if adapter == "librequake" else say("Quake (classic)", "Quake (klasyczny)"),
            "message": f"Próbka {map_name}/{texture}. Do podmiany użyj silnika Quakespasm.",
            "searchHint": hint, "installed": (workdir / JOURNAL).is_file()}


def prepare_sample(root, workdir, adapter, mode, scale, max_size, cancel, progress, *, legacy_lanczos, test_marker):
    if mode != "Remaster Tekstur" or scale not in (2, 4):
        raise RemasterError("Próbka obsługuje Remaster Tekstur w skali 2× lub 4×.")
    workdir.mkdir(parents=True, exist_ok=True)
    with (workdir / "quake.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (workdir / JOURNAL).exists():
            raise RemasterError("Najpierw cofnij zainstalowaną próbkę.")
        return _prepare(root, workdir, adapter, mode, scale, max_size, cancel, progress, legacy_lanczos, test_marker)


def _prepare(root, workdir, adapter, mode, scale, max_size, cancel, progress, legacy_lanczos, test_marker):
    archives = _archives(root)
    index = [(pak, _entries(pak)) for pak in archives]
    map_name, texture, hint = SAMPLES[adapter]
    progress("export", 20, "Odczyt tekstury z mapy BSP…")
    archive, bsp = _read(index, f"maps/{map_name}.bsp", 64 * 1024 * 1024)
    _, palette = _read(index, "gfx/palette.lmp", 768)
    image = _texture(bsp, texture, palette)
    if max_size <= max(image.size):
        raise RemasterError("Podnieś limit rozmiaru. Tekstura już osiąga wybrany limit.")
    source = workdir / f"{texture}.png"
    image.save(source)
    progress("process", 50, "Skalowanie tekstury…")
    manifest = texture_remaster.prepare(source, workdir, mode, scale, max_size, cancel_event=cancel,
                                        legacy_lanczos=legacy_lanczos)
    output = Path(manifest["records"][0]["output"])
    with Image.open(output) as processed:
        processed = processed.convert("RGB")
    if test_marker:
        draw = ImageDraw.Draw(processed)
        stripe = max(1, processed.width // 8)
        for x in range(0, processed.width, stripe * 2):
            draw.rectangle((x, 0, x + stripe - 1, processed.height - 1), fill="#ff00ff")
        processed.save(output)
        manifest["records"][0]["output_sha256"] = sha256(output)
    replacement = workdir / "sample.tga"
    processed.save(replacement)
    if cancel.is_set():
        raise RemasterError("cancelled")
    manifest.update(testMarker=test_marker, packageHash=sha256(replacement),
                    sourceArchives={pak.name: sha256(pak) for pak in archives})
    (workdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {"manifest": manifest, "sampleName": f"{archive} / maps/{map_name}.bsp / {texture}",
            "searchHint": hint, "installIssue": _override(root, adapter, index)}


def apply(root, workdir, adapter, restore=False):
    workdir.mkdir(parents=True, exist_ok=True)
    with (workdir / "quake.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        target = _target(root, adapter)
        journal = workdir / JOURNAL
        if restore:
            if any(path.is_symlink() for path in (root / "id1", target.parent.parent, target.parent, target)):
                raise RemasterError("Ścieżka próbki zawiera dowiązanie. Zachowano bieżące pliki.")
            if target.is_file() and journal.is_file() and sha256(target) == journal.read_text(encoding="ascii"):
                target.unlink()
            elif target.exists() or not journal.is_file():
                raise RemasterError("Zamiennik zmienił się po instalacji. Zachowano bieżącą wersję.")
            journal.unlink()
            return {"success": True}
        if journal.exists():
            raise RemasterError("Najpierw cofnij zainstalowaną próbkę.")
        manifest = texture_remaster.load_manifest(workdir)
        archives = _archives(root)
        if {pak.name: sha256(pak) for pak in archives} != manifest.get("sourceArchives"):
            raise RemasterError("Archiwa gry zmieniły się. Przygotuj próbkę ponownie.")
        issue = _override(root, adapter, [(pak, _entries(pak)) for pak in archives])
        if issue:
            raise RemasterError(issue)
        source = workdir / "sample.tga"
        expected = manifest["packageHash"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(target.parent).free < source.stat().st_size:
            raise RemasterError("Brakuje miejsca na próbkę Quake.")
        with tempfile.NamedTemporaryFile(dir=target.parent) as staged:
            with source.open("rb") as payload:
                shutil.copyfileobj(payload, staged)
            staged.flush()
            os.fsync(staged.fileno())
            if sha256(Path(staged.name)) != expected:
                raise RemasterError("Gotowa tekstura ma niezgodną sumę SHA-256.")
            with journal.open("x", encoding="ascii") as intent:
                intent.write(expected)
                intent.flush()
                os.fsync(intent.fileno())
            try:
                target.hardlink_to(staged.name)
            except OSError:
                journal.unlink()
                raise
        return {"success": True}
