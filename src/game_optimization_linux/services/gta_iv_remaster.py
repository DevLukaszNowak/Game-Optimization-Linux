from __future__ import annotations

import fcntl
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import zlib
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .remaster_text import say
from .texture_remaster import RemasterError, prepare, sha256
from . import gta_iv_crypto

WTD_PATH = ("pc", "textures", "skydome.wtd")
SAMPLE_TEXTURE = b"moon"
SIGN_TEXTURE = b"ks_cabretsign_1"
SIGN_ARCHIVE = ("pc", "data", "maps", "east", "brook_s3.img")
SIGN_MODEL = "og_bs3blk02a.wdr"
SIGN_MOD = "GameOpti-TEST-Perestroika.img"
SIGN_REGION = {"x": 0.046875, "y": 0.59375, "width": 0.921875, "height": 0.3125}
SIGN_HINT = (
    "Czerwony napis PERESTROIKA nad wejściem do klubu na Tulsa Street, "
    "między Mohawk Avenue a Oneida Avenue w Hove Beach (Broker)."
)
IMG_BLOCK = 2048
IMG_MAGIC = 0xA94E2A52
DRAWABLE = 110
TEXTURE_DICTIONARY = 8
FULL_MOON_REGION = {"x": 0.0, "y": 0.5, "width": 0.25, "height": 1 / 6}
SAMPLE_HINT = (
    "Księżyc nad Hove Beach. Po pierwszej misji wyjdź z mieszkania Romana "
    "na Mohawk Avenue i spójrz w niebo przy bezchmurnej nocy."
)
SAMPLE_HINTS = {
    "moon": SAMPLE_HINT,
    "perestroika": SIGN_HINT,
    "metal": "Metalowa roleta z modelu budynku klubu Perestroika przy Tulsa Street w Hove Beach.",
}
MODEL_TEXTURES = {
    "perestroika": ("Szyld Perestroika", SIGN_TEXTURE, SIGN_REGION),
    "metal": ("Metalowa roleta", b"am_metaldoor1", {"x": 0.0, "y": 0.0625, "width": 0.5, "height": 0.375}),
}
SYSTEM_BASE = 0x50000000
GRAPHICS_BASE = 0x60000000
MAX_WTD_BYTES = 64 * 1024 * 1024
BLOCK_BYTES = {b"DXT1": 8, b"DXT3": 16, b"DXT5": 16}
UNCOMPRESSED_BGRA = b"\x15\x00\x00\x00"


def _child(directory: Path, name: str) -> Path:
    exact = directory / name
    if exact.exists():
        return exact
    if directory.is_dir():
        matches = [item for item in directory.iterdir() if item.name.casefold() == name.casefold()]
        if len(matches) == 1:
            return matches[0]
    return exact


def _game_directory(root: Path) -> tuple[Path, str]:
    root = root.resolve()
    if not _child(root, "GTAIV.exe").is_file():
        root = _child(root, "GTAIV").resolve()
    if not _child(root, "GTAIV.exe").is_file():
        raise RemasterError("Nie znaleziono GTAIV.exe w wybranej instalacji GTA IV.")
    gta_iv_crypto.use_executable(_child(root, "GTAIV.exe"))
    first_episode = _child(root, "TLAD").is_dir()
    second_episode = _child(root, "TBoGT").is_dir()
    edition = "GTA IV Complete Edition" if first_episode and second_episode else say("GTA IV on PC", "GTA IV na PC")
    return root, edition


def _installed_wtd(root: Path) -> Path:
    root, _ = _game_directory(root)
    path = root
    for part in WTD_PATH:
        path = _child(path, part)
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise RemasterError("Nie znaleziono dostępnego pliku pc/textures/skydome.wtd w instalacji GTA IV.")
    return path.resolve()


def detect(root: Path) -> str:
    _, edition = _game_directory(root)
    return edition


def _read_u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _segment_size(count: int, shift: int) -> int:
    return count << (8 + shift)


def _row_bytes(width: int, fourcc: bytes) -> int:
    return width * 4 if fourcc == UNCOMPRESSED_BGRA else ((width + 3) // 4) * BLOCK_BYTES[fourcc]


def _dds_size(width: int, height: int, fourcc: bytes) -> int:
    rows = height if fourcc == UNCOMPRESSED_BGRA else (height + 3) // 4
    return _row_bytes(width, fourcc) * rows


def _decode_dds(pixels: bytes, width: int, height: int, fourcc: bytes) -> Image.Image:
    size = _dds_size(width, height, fourcc)
    if fourcc == UNCOMPRESSED_BGRA:
        return Image.frombytes("RGBA", (width, height), pixels[:size], "raw", "BGRA")
    header = struct.pack("<7I44xII4s20xI16x", 124, 0x81007, height, width, size, 0, 0, 32, 4, fourcc, 0x1000)
    with Image.open(BytesIO(b"DDS " + header + pixels[:size])) as image:
        return image.convert("RGBA")


def _encode_dds(image: Image.Image, fourcc: bytes, levels: int, cancel) -> bytes:
    width, height = image.size
    mipmaps = []
    for level in range(levels):
        _check_cancel(cancel)
        size = (max(1, width >> level), max(1, height >> level))
        mip = image if level == 0 else image.resize(size, Image.Resampling.LANCZOS)
        if fourcc == UNCOMPRESSED_BGRA:
            mipmaps.append(mip.tobytes("raw", "BGRA"))
            continue
        if fourcc == b"DXT1":
            mip = mip.copy()
            mip.putalpha(mip.getchannel("A").point(lambda value: 255 if value >= 128 else 0))
        encoded = BytesIO()
        mip.save(encoded, format="DDS", pixel_format=fourcc.decode("ascii"))
        data = encoded.getvalue()
        if data[84:88] != fourcc or len(data[128:]) != _dds_size(*size, fourcc):
            raise RemasterError("Nie udało się zachować formatu DDS tekstury GTA IV.")
        mipmaps.append(data[128:])
    return b"".join(mipmaps)


@dataclass(frozen=True)
class _Texture:
    structure: int
    pointer: int
    width: int
    height: int
    fourcc: bytes
    levels: int
    size: int


@dataclass
class _Dictionary:
    flags: int
    system: bytes
    graphics: bytes
    kind: int = TEXTURE_DICTIONARY
    external_materials: dict | None = None

    @classmethod
    def read(cls, data: bytes, kind=TEXTURE_DICTIONARY, *, sector_padding=False) -> _Dictionary:
        if len(data) < 14 or data[:4] != b"RSC\x05" or _read_u32(data, 4) != kind:
            raise RemasterError("Nieobsługiwany typ zasobu RSC5 w GTA IV.")
        flags = _read_u32(data, 8)
        system_size = _segment_size(flags & 0x7FF, (flags >> 11) & 15)
        graphics_size = _segment_size((flags >> 15) & 0x7FF, (flags >> 26) & 15)
        if system_size < 32 or not graphics_size or system_size + graphics_size > MAX_WTD_BYTES:
            raise RemasterError("Niepoprawne rozmiary segmentów RSC5.")
        size = system_size + graphics_size
        try:
            stream = zlib.decompressobj(-zlib.MAX_WBITS)
            pages = stream.decompress(data[14:], size + 1)
        except zlib.error as error:
            raise RemasterError("Nie można rozpakować zasobu RSC5.", str(error)) from error
        if data[12] != 0x78 or int.from_bytes(data[12:14], "big") % 31 or not stream.eof or len(pages) != size:
            raise RemasterError("Zasób RSC5 jest niekompletny.")
        # Some IMG writers omit Adler-32 and pad the remaining sector with zeros.
        trailer = stream.unused_data
        if trailer and any(trailer[:4]) and trailer[:4] != struct.pack(">I", zlib.adler32(pages)):
            raise RemasterError("Nieprawidłowa suma kontrolna zasobu RSC5.")
        if sector_padding and (len(trailer) > IMG_BLOCK + 3 or any(trailer[4:])):
            raise RemasterError("Dodatkowe dane za zasobem RSC5 w VER2.")
        return cls(flags, pages[:system_size], pages[system_size:], kind)

    def entries(self):
        base = 0
        if self.kind == DRAWABLE:
            group = _read_u32(self.system, 8) - SYSTEM_BASE
            if not 0 <= group <= len(self.system) - 8:
                raise RemasterError("Model WDR ma nieprawidłową grupę materiałów.")
            base = _read_u32(self.system, group + 4) - SYSTEM_BASE
            if not 0 <= base <= len(self.system) - 32:
                raise RemasterError("Model WDR nie zawiera słownika tekstur.")
        table = _read_u32(self.system, base + 0x18) - SYSTEM_BASE
        count = struct.unpack_from("<H", self.system, base + 0x1C)[0]
        if not 0 <= table <= len(self.system) - count * 4 or count > 4096:
            raise RemasterError("Niepoprawna tablica tekstur w zasobie GTA IV.")
        for entry in range(count):
            structure = _read_u32(self.system, table + entry * 4) - SYSTEM_BASE
            if not 0 <= structure <= len(self.system) - 0x50:
                raise RemasterError("Niepoprawny adres tekstury w zasobie GTA IV.")
            name_offset = _read_u32(self.system, structure + 0x14) - SYSTEM_BASE
            name_end = self.system.find(b"\0", name_offset, name_offset + 512)
            if not 0 <= name_offset < name_end:
                raise RemasterError("Niepoprawna nazwa tekstury w zasobie GTA IV.")
            name = self.system[name_offset:name_end].lower().removeprefix(b"pack:/").removesuffix(b".dds")
            yield name, structure

    def find(self, wanted: bytes) -> _Texture:
        for name, structure in self.entries():
            if name == wanted:
                return self._texture(structure)
        raise RemasterError(f"Nie znaleziono tekstury {wanted.decode()} w zasobie GTA IV.")

    def _texture(self, structure: int) -> _Texture:
        width, height, fourcc = struct.unpack_from("<HH4s", self.system, structure + 0x1C)
        levels = max(1, self.system[structure + 0x27])
        if fourcc not in BLOCK_BYTES and fourcc != UNCOMPRESSED_BGRA:
            raise RemasterError("Tekstura GTA IV ma nieobsługiwany format pikseli.")
        if not (1 <= width <= 4096 and 1 <= height <= 4096):
            raise RemasterError("Tekstura GTA IV ma nieobsługiwany format pikseli lub wymiary.")
        if levels > max(width, height).bit_length():
            raise RemasterError("Tekstura GTA IV ma niepoprawną liczbę mipmap.")
        size = sum(_dds_size(max(1, width >> level), max(1, height >> level), fourcc)
                   for level in range(levels))
        for pointer in (structure + 0x48, structure + 0x44):
            start = _read_u32(self.system, pointer) - GRAPHICS_BASE
            if 0 <= start <= len(self.graphics) - size:
                return _Texture(structure, pointer, width, height, fourcc, levels, size)
        raise RemasterError("Niepoprawne położenie pikseli tekstury GTA IV.")

    def pixels(self, texture: _Texture) -> bytes:
        start = _read_u32(self.system, texture.pointer) - GRAPHICS_BASE
        return self.graphics[start:start + texture.size]

    @staticmethod
    def output_levels(texture, size):
        if texture.levels == 1:
            return 1
        skipped = max(texture.width, texture.height).bit_length() - texture.levels
        return max(1, max(size).bit_length() - skipped)

    def replace(self, texture: _Texture, image: Image.Image, cancel) -> bytes:
        width, height = image.size
        levels = self.output_levels(texture, image.size)
        pixels = _encode_dds(image, texture.fourcc, levels, cancel)
        shift = (self.flags >> 26) & 15
        while len(pixels) > (4096 << shift):
            shift += 1
        main_page = 4096 << shift
        start = ((len(self.graphics) + main_page - 1) // main_page) * main_page
        # RSC5 maps a partial last page as separate blocks, splitting the mip chain.
        end = start + main_page
        graphics_pages = end // main_page
        count = graphics_pages * 16
        sys_count = self.flags & 0x7FF
        system_pages = (sys_count >> 4) + (sys_count & 15).bit_count()
        if count > 0x7FF or shift > 15 or system_pages + graphics_pages > 128 or end + len(self.system) > MAX_WTD_BYTES:
            raise RemasterError("Tekstura przekracza rozmiar obsługiwany przez zasoby GTA IV.")
        system = bytearray(self.system)
        struct.pack_into("<HH", system, texture.structure + 0x1C, width, height)
        stride = _dds_size(width, height, texture.fourcc) // height
        struct.pack_into("<H", system, texture.structure + 0x24, stride)
        system[texture.structure + 0x27] = levels
        struct.pack_into("<I", system, texture.pointer, GRAPHICS_BASE + start)
        flags = (self.flags & 0xC0007FFF) | (count << 15) | (shift << 26)
        data = system + self.graphics.ljust(start, b"\x00") + pixels.ljust(main_page, b"\x00")
        return struct.pack("<4sII", b"RSC\x05", self.kind, flags) + zlib.compress(data)


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise RemasterError("cancelled")


def _atomic_json(path: Path, data: dict) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
            temporary.replace(path)
            _sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def _sign_source(root):
    directory, _ = _game_directory(root)
    source = directory
    for part in SIGN_ARCHIVE:
        source = _child(source, part)
    if not source.resolve().is_relative_to(directory) or not source.is_file():
        raise RemasterError("Nie znaleziono archiwum pc/data/maps/east/brook_s3.img.")
    return source.resolve()


def _indexed_sign(data):
    invalid = "Nieprawidłowy spis modeli w archiwum IMG gry GTA IV."
    if len(data) < 20:
        raise RemasterError(invalid)
    _, version, count, size, stride, _ = struct.unpack_from("<IIIIHH", data)
    if (version != 3 or stride != 16 or count > 100_000
            or not count * 17 <= size <= min(len(data) - 20, 16 * 1024 * 1024)):
        raise RemasterError(invalid)
    names = data[20 + count * stride:20 + size].lower().split(b"\0", count)
    if len(names) != count + 1:
        raise RemasterError(invalid)
    wanted = SIGN_MODEL.encode("ascii")
    if names[:-1].count(wanted) != 1:
        raise RemasterError(f"Archiwum IMG musi zawierać dokładnie jeden model {SIGN_MODEL}.")
    entry = 20 + names.index(wanted) * stride
    flags, kind, sector, blocks, padding = struct.unpack_from("<IIIHH", data, entry)
    start = sector * IMG_BLOCK
    end = start + blocks * IMG_BLOCK
    if kind != DRAWABLE or not blocks or start < 20 + size or end > len(data):
        raise RemasterError(invalid)
    model = memoryview(data)[start:end - (padding & 0x7FF)]
    if len(model) < 14 or _read_u32(model, 8) & 0x3FFFFFFF != flags & 0x3FFFFFFF:
        raise RemasterError(invalid)
    return _Dictionary.read(model, DRAWABLE)


def _sign_dictionary(data, cancel):
    _check_cancel(cancel)
    if len(data) >= 4 and _read_u32(data, 0) == IMG_MAGIC:
        return _indexed_sign(data)
    if len(data) >= 20:
        header = gta_iv_crypto.decrypt(data[:20])
        if _read_u32(header, 0) == IMG_MAGIC:
            _, version, count, length, stride, _ = struct.unpack("<IIIIHH", header)
            if version == 3 and stride == 16 and count and count * 17 <= length <= len(data) - 20:
                table = gta_iv_crypto.decrypt(data[20:20 + length])
                return _indexed_sign(header + table + data[20 + length:])
    # IMG3 stores complete RSC5 resources on 2048-byte sector boundaries.
    matches = []
    for offset in range(IMG_BLOCK, len(data) - 14, IMG_BLOCK):
        _check_cancel(cancel)
        if not data.startswith(b"RSC\x05\x6e\0\0\0", offset):
            continue
        flags = _read_u32(data, offset + 8)
        size = _segment_size(flags & 0x7FF, (flags >> 11) & 15)
        if not 32 <= size <= MAX_WTD_BYTES:
            continue
        payload = memoryview(data)[offset:offset + MAX_WTD_BYTES]
        try:
            system = zlib.decompressobj(-zlib.MAX_WBITS).decompress(payload[14:], size)
        except zlib.error:
            continue
        if SIGN_TEXTURE not in system.lower():
            continue
        dictionary = _Dictionary.read(payload, DRAWABLE)
        dictionary.find(SIGN_TEXTURE)
        matches.append(dictionary)
        if len(matches) > 1:
            raise RemasterError("W brook_s3.img znaleziono kilka modeli z tym szyldem.")
    if not matches:
        raise RemasterError("W brook_s3.img nie znaleziono obsługiwanej wersji szyldu Perestroika.")
    return matches[0]


def _sign_package(model):
    name = SIGN_MODEL.encode("ascii") + b"\0"
    header = struct.pack("<IIIIHH", IMG_MAGIC, 3, 1, 16 + len(name), 16, 0xE9)
    padding = -len(model) % IMG_BLOCK
    blocks = (len(model) + padding) // IMG_BLOCK
    entry = struct.pack("<IIIHH", _read_u32(model, 8) | 0xC0000000, DRAWABLE, 1, blocks, padding | 0x2000)
    return (header + entry + name).ljust(IMG_BLOCK, b"\0") + model + bytes(padding)


def _sign_target(root):
    directory, _ = _game_directory(root)
    folder = _child(directory, "update")
    target = _child(folder, SIGN_MOD)
    if folder.is_symlink() or target.is_symlink() or not target.resolve().is_relative_to(directory):
        raise RemasterError("Nie można bezpiecznie zapisać próbki w katalogu update.")
    return target


def sign_install_issue(root):
    directory, _ = _game_directory(root)
    plugins = _child(directory, "plugins")
    if not plugins.is_dir() or not any(
        p.is_file() and p.name.casefold().endswith("fusionfix.asi") for p in plugins.iterdir()
    ):
        return "Do wczytania próbki w grze potrzebny jest FusionFix z aktywnym Fusion Overloaderem. Porównanie jest dostępne."
    if _sign_target(root).exists():
        return f"W katalogu update istnieje już {SIGN_MOD}. Zachowano ten plik."
    return ""


def prepare_sample(root: Path, workdir: Path, mode: str, scale: int, max_size: int, cancel, progress, sample="moon",
                   *, legacy_lanczos=False, test_marker=False) -> dict:
    if mode != "Remaster Tekstur":
        raise RemasterError("Próbka GTA IV obsługuje tryb Remaster Tekstur.")
    if sample not in SAMPLE_HINTS:
        raise RemasterError("Nieznana próbka GTA IV.")
    if scale not in (2, 4) or not 1 <= max_size <= 4096:
        raise RemasterError("Wybierz skalę 2× lub 4× i limit do 4096 px.")
    workdir.mkdir(parents=True, exist_ok=True)
    with (workdir / "gta-iv.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (workdir / "gta-batch.json").exists():
            raise RemasterError("Najpierw zakończ remaster całej gry.")
        if installed(root, workdir):
            raise RemasterError("Cofnij zainstalowaną próbkę GTA IV przed przygotowaniem kolejnej.")
        return _prepare(root, workdir, mode, scale, max_size, cancel, progress, sample,
                        legacy_lanczos, test_marker and sample == "moon")


def _prepare(root, workdir, mode, scale, max_size, cancel, progress, sample, legacy_lanczos, test_marker):
    embedded = sample in MODEL_TEXTURES
    name, texture_name, region = MODEL_TEXTURES.get(sample, ("Księżyc", SAMPLE_TEXTURE, FULL_MOON_REGION))
    hint = SAMPLE_HINTS[sample]
    original = _sign_source(root) if embedded else _installed_wtd(root)
    progress("export", 15, f"Odczyt tekstury z pliku {original.name}…")
    _check_cancel(cancel)
    limit = 256 * 1024 * 1024 if embedded else MAX_WTD_BYTES
    if original.stat().st_size > limit:
        raise RemasterError(f"Plik {original.name} przekracza obsługiwany rozmiar.")
    data = original.read_bytes()
    dictionary = _sign_dictionary(data, cancel) if embedded else _Dictionary.read(data)
    texture = dictionary.find(texture_name)
    if max_size <= max(texture.width, texture.height):
        raise RemasterError("Podnieś limit rozmiaru. Tekstura już osiąga wybrany limit.")
    before = workdir / f"{sample}.png"
    _decode_dds(dictionary.pixels(texture), texture.width, texture.height, texture.fourcc).save(before)
    progress("process", 45, "Skalowanie tekstury…")
    manifest = prepare(before, workdir, mode, scale, max_size, limit=1, cancel_event=cancel,
                       legacy_lanczos=legacy_lanczos)
    record = manifest["records"][0]
    progress("pack", 75, "Kodowanie i sprawdzanie gotowej próbki…")
    after = Path(record["output"])
    with Image.open(after) as image:
        expected_size = image.size
        if test_marker:
            alpha = image.getchannel("A")
            stripe_width = max(1, image.width // 32)
            draw = ImageDraw.Draw(image)
            for x in range(0, image.width, stripe_width * 2):
                draw.rectangle((x, 0, x + stripe_width - 1, image.height - 1), fill="#ff00ff")
            image.putalpha(alpha)
        rebuilt = dictionary.replace(texture, image, cancel)
    _check_cancel(cancel)
    replacement = workdir / (SIGN_MOD if embedded else "GameOpti-TEST-skydome.wtd")
    replacement.write_bytes(_sign_package(rebuilt) if embedded else rebuilt)
    packaged = replacement.read_bytes()
    checked = _sign_dictionary(packaged, cancel) if embedded else _Dictionary.read(packaged)
    written = checked.find(texture_name)
    expected_levels = dictionary.output_levels(texture, expected_size)
    if (written.width, written.height) != expected_size or written.fourcc != texture.fourcc or written.levels != expected_levels:
        raise RemasterError("Zapisana tekstura GTA IV ma niezgodny format, rozmiar lub liczbę mipmap.")
    _decode_dds(checked.pixels(written), written.width, written.height, written.fourcc).save(after)
    _check_cancel(cancel)
    _, edition = _game_directory(root)
    manifest.update(game=edition, archive=str(replacement), sampleName=name, searchHint=hint,
                    comparisonRegion=region, testMarker=test_marker)
    record["output_sha256"] = sha256(after)
    _atomic_json(workdir / "manifest.json", manifest)
    _atomic_json(workdir / "gta-iv.json", {
        "sample": sample,
        "target": str(original),
        "before": hashlib.sha256(data).hexdigest(),
        "after": hashlib.sha256(packaged).hexdigest(),
    })
    sample_label = name if embedded else f"{name} · pc/textures/{original.name} / moon.dds"
    return {"workdir": str(workdir), "manifest": manifest, "source": str(before),
            "searchHint": hint, "sampleName": sample_label, "edition": edition,
            "installIssue": sign_install_issue(root) if embedded else ""}


def _sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _journal(workdir: Path) -> dict:
    journal = workdir / "gta-iv.json"
    if not journal.is_file():
        raise RemasterError("Najpierw przygotuj próbkę GTA IV.")
    return json.loads(journal.read_text(encoding="utf-8"))


def installed_sample(root, workdir):
    if not (workdir / "gta-iv.json").is_file():
        return ""
    journal = _journal(workdir)
    if journal.get("sample") in MODEL_TEXTURES:
        if journal.get("installing") and _sign_target(root).is_file():
            return journal["sample"]
    elif (workdir / "gta-iv-original.wtd").is_file():
        target = _installed_wtd(root)
        if str(target) != journal["target"] or sha256(target) != journal["before"]:
            return "moon"
    return ""


def installed(root: Path, workdir: Path) -> bool:
    return bool(installed_sample(root, workdir))


def _copy_verified(source: Path, target: Path, expected: str, guard=None) -> None:
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            with source.open("rb") as original:
                shutil.copyfileobj(original, handle, length=1024 * 1024)
                os.fchmod(handle.fileno(), (target if target.is_file() else source).stat().st_mode & 0o777)
            handle.flush()
            os.fsync(handle.fileno())
            if sha256(temporary) != expected:
                raise RemasterError("Kopia pliku GTA IV ma niezgodną sumę SHA-256.")
            if guard and (not target.is_file() or sha256(target) != guard):
                raise RemasterError("Plik GTA IV zmienił się podczas operacji. Zachowano bieżącą wersję.")
            temporary.replace(target)
            _sync_directory(target.parent)
        finally:
            temporary.unlink(missing_ok=True)


def _free_space(allocations: tuple[tuple[Path, int], ...]) -> None:
    volumes = {}
    for directory, size in allocations:
        device = directory.stat().st_dev
        prior_size, _ = volumes.get(device, (0, directory))
        volumes[device] = (prior_size + size, directory)
    for size, directory in volumes.values():
        if shutil.disk_usage(directory).free < size:
            raise RemasterError("Brakuje miejsca na zweryfikowaną kopię i podmianę pliku GTA IV.")


def _install_sign(root, workdir, journal):
    issue = sign_install_issue(root)
    if issue:
        raise RemasterError(issue)
    original = _sign_source(root)
    if str(original) != journal["target"] or sha256(original) != journal["before"]:
        raise RemasterError("Archiwum brook_s3.img zmieniło się. Przygotuj próbkę ponownie.")
    target = _sign_target(root)
    target.parent.mkdir(exist_ok=True)
    package = workdir / SIGN_MOD
    _free_space(((target.parent, package.stat().st_size),))
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            with package.open("rb") as source:
                shutil.copyfileobj(source, handle)
            handle.flush()
            os.fsync(handle.fileno())
            if sha256(temporary) != journal["after"]:
                raise RemasterError("Kopia moda z próbką ma niezgodną sumę SHA-256.")
            journal["installing"] = True
            _atomic_json(workdir / "gta-iv.json", journal)
            try:
                target.hardlink_to(temporary)
            except OSError as error:
                journal["installing"] = False
                _atomic_json(workdir / "gta-iv.json", journal)
                raise RemasterError("Nie udało się dodać moda do katalogu update.", str(error)) from error
            _sync_directory(target.parent)
        finally:
            temporary.unlink(missing_ok=True)
    return {"success": True, "archive": str(target)}


def _checked_journal(workdir, sample):
    journal = _journal(workdir)
    if journal.get("sample", "moon") != sample:
        raise RemasterError("Wybrana próbka różni się od przygotowanej. Odśwież widok gry.")
    return journal


def install(root: Path, workdir: Path, sample="moon") -> dict:
    with (workdir / "gta-iv.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (workdir / "gta-batch.json").exists():
            raise RemasterError("Najpierw zakończ remaster całej gry.")
        journal = _checked_journal(workdir, sample)
        if sample in MODEL_TEXTURES:
            return _install_sign(root, workdir, journal)
        target = _installed_wtd(root)
        replacement = workdir / "GameOpti-TEST-skydome.wtd"
        backup = workdir / "gta-iv-original.wtd"
        if str(target) != journal["target"] or sha256(target) != journal["before"]:
            raise RemasterError("Plik GTA IV zmienił się od czasu przygotowania próbki.")
        _free_space(((workdir, target.stat().st_size), (target.parent, replacement.stat().st_size)))
        _copy_verified(target, backup, journal["before"])
        _copy_verified(replacement, target, journal["after"], guard=journal["before"])
        return {"success": True, "archive": str(target)}


def restore(root: Path, workdir: Path, sample="moon") -> dict:
    with (workdir / "gta-iv.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        journal = _checked_journal(workdir, sample)
        if sample in MODEL_TEXTURES:
            target = _sign_target(root)
            if not journal.get("installing") or not target.is_file() or sha256(target) != journal["after"]:
                raise RemasterError("Mod z próbką został zmieniony lub usunięty. Zachowano pozostałe pliki.")
            target.unlink()
            _sync_directory(target.parent)
            journal["installing"] = False
            _atomic_json(workdir / "gta-iv.json", journal)
            return {"success": True}
        target = _installed_wtd(root)
        backup = workdir / "gta-iv-original.wtd"
        if str(target) != journal["target"] or sha256(target) != journal["after"]:
            raise RemasterError("Plik GTA IV zmienił się po instalacji próbki. Zachowano bieżącą wersję.")
        _free_space(((target.parent, backup.stat().st_size),))
        _copy_verified(backup, target, journal["before"], guard=journal["after"])
        backup.unlink()
        _sync_directory(backup.parent)
        return {"success": True}
