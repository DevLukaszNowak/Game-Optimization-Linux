from __future__ import annotations

from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from dataclasses import dataclass
import hashlib
import math
import os
import re
import struct
from threading import Lock
import zlib

from . import gta_iv_materials as materials
from . import gta_iv_remaster as gta
from . import gta_iv_crypto
from .remaster_text import say
from .texture_remaster import RemasterError
from .texture_upscale import upscale

BLOCK = gta.IMG_BLOCK
WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))
_LARGE = Lock()  # a 4096 px texture needs several hundred MB while it is processed
UNREADABLE_INDEX = "Brak czytelnego indeksu IMG3."
KINDS = {".wtd": gta.TEXTURE_DICTIONARY, ".wdr": gta.DRAWABLE}
NORMAL = re.compile(r"normal|bump|(?:^|_)(?:n|nm|nrm|norm|nmap|nml|nor|ddn)\d*(?:_|$)")
MASK = re.compile(r"mask|alpha|opacity|spec|gloss|rough|height|metallic|reflect|occlu|shadow|noise|glow|emiss|"
                  r"(?:^|_)(?:a|s|m|sp|rma|orm|ao|disp|depth|env|detail|id|lightmap)\d*(?:_|$)")
COLOR = re.compile(r"(?:^|_)(?:d|diff|dif|diffuse|albedo|col|color|colour|basecolor|base_color|rgb)\d*(?:_|$)|"
                   r"brick|concrete|asphalt|pavement|cobble|plaster|graffiti|billboard|poster|wallpaper|"
                   r"wood|carpet|metaldoor|storefront|russign|russiansign|hovesigns|cabretsign|"
                   r"(?:^|_)(?:moon|starfield|galaxy|sign|road|wall|floor|roof|door|fence|grass|shop|"
                   r"facade|sidewalk|tiles?|stone|sand|bark|leaves|fabric|cloth|paint|decal)\d*(?:_|$)")

# Resource names use a lod prefix even without a separator. For individual
# textures require a separate marker so shared dictionaries stay usable.
LOD_PATTERN = re.compile(r"(?:^|[_.-])lod\d*(?:[_.-]|$)", re.IGNORECASE)

CATEGORIES = ("faces", "characters", "vehicles", "world", "other")
DEFAULT_CATEGORIES = ("characters", "vehicles", "world", "other")
PED_ARCHIVES = {"componentpeds.img", "playerped.rpf", "playerped.img"}
VEHICLE_ARCHIVES = {"vehicles.img", "vehicles_e1.img", "vehicles_e2.img"}
PED_DIFFUSE = re.compile(r"(?:head|hair|teef|uppr|lowr|feet|hand|accs|suse|p_eyes|p_head|p_ears)"
                         r"_diff_\d{3}_[a-z](?:_uni|_whi|_bla|_lat|_asi|_ara)?")


def category_selection(categories):
    if categories is None:
        return list(DEFAULT_CATEGORIES)
    if any(key not in CATEGORIES for key in categories):
        raise RemasterError(say("Unknown texture category.", "Nieznana kategoria tekstur."))
    return [key for key in CATEGORIES if key in categories]


def _component(name):
    return re.split(r"[/\\]", name.lower())[-1].split(".")[0].split("_")[0]


def texture_category(path, resource_name, name):
    parts = str(path).lower().replace("\\", "/").split("/")
    if parts[0] in ("tlad", "tbogt"):
        parts = parts[1:]
    if parts[:3] == ["pc", "data", "maps"]:
        return "world"
    if VEHICLE_ARCHIVES.intersection(parts):
        return "vehicles"
    if "pedprops.img" in parts:
        return "characters"
    if not PED_ARCHIVES.intersection(parts):
        return "other"
    component = _component(name.decode("latin1"))
    if component not in {"head", "hair", "teef", "uppr", "lowr", "feet", "hand", "accs", "suse"}:
        component = _component(resource_name)
    return "faces" if component in {"head", "hair", "teef"} else "characters"


def _is_lod(name, *, resource=False):
    if isinstance(name, bytes):
        name = name.decode("latin1")
    stem = re.split(r"[/\\]", name)[-1]
    return (resource and stem.lower().startswith("lod")) or bool(LOD_PATTERN.search(stem))


def _skip(name, *, ped=False):
    stem = re.split(r"[/\\]", name.decode("ascii", "replace"))[-1].replace("-", "_").replace(".", "_")
    if NORMAL.search(stem):
        return "mapy normalnych i wypukłości"
    if ped and PED_DIFFUSE.fullmatch(stem):
        return ""
    if MASK.search(stem):
        return "maski i mapy pomocnicze"
    if not COLOR.search(stem):
        return "nierozpoznane przeznaczenie"
    return ""


@dataclass(frozen=True)
class Entry:
    index: int
    name: str
    start: int
    length: int
    flags: int
    kind: int
    padding: int
    ver2: bool = False
    stored_size: bool = False
    encrypted: bool = False

    def read(self, source):
        if self.length > gta.MAX_WTD_BYTES + 1024 * 1024:
            raise RemasterError("Za duży zasób RSC5.")
        source.seek(self.start)
        data = source.read(self.length - (self.padding & 2047))
        if self.start and not self.ver2 and (len(data) < 14 or (gta._read_u32(data, 8) ^ self.flags) & 0x3FFFFFFF):
            raise RemasterError("Niezgodne flagi zasobu i indeksu IMG.")
        return gta._Dictionary.read(data, self.kind, sector_padding=self.ver2)


def _validate(entries, end, size, version):
    entries.sort(key=lambda e: e.start)
    for entry in entries:
        if not entry.name or not entry.length or entry.start + entry.length > size:
            raise RemasterError(f"Uszkodzony wpis {version}.")
        if entry.start < end:
            raise RemasterError(f"Wpisy {version} nakładają się.")
        end = entry.start + entry.length
    return entries


def _ver2(source, header, size):
    count = gta._read_u32(header, 4)
    end = 8 + count * 32
    if count > 100_000 or end > size:
        raise RemasterError("Niepoprawny rozmiar indeksu VER2.")
    source.seek(8)
    table = source.read(count * 32)
    if len(table) != count * 32:
        raise RemasterError("Niepełny indeks VER2.")
    entries = []
    for i, (sector, streaming, stored, raw) in enumerate(struct.iter_unpack("<IHH24s", table)):
        if (streaming and stored) or b"\0" not in raw:
            raise RemasterError("Nieobsługiwany wpis VER2.")
        name = raw.partition(b"\0")[0].decode("latin1").lower()
        kind = KINDS.get("." + name.rsplit(".", 1)[-1], 0)
        entries.append(Entry(i, name, sector * BLOCK, (streaming or stored) * BLOCK,
                             0, kind, 0, ver2=True, stored_size=bool(stored)))
    return _validate(entries, end, size, "VER2")


def _index(source, suffix, size):
    if suffix in KINDS:
        return [Entry(0, "", 0, size, 0, KINDS[suffix], 0)]
    source.seek(0)
    raw_header = source.read(20)
    header = raw_header
    encrypted = False
    if len(raw_header) >= 20 and gta._read_u32(raw_header, 0) != gta.IMG_MAGIC and not raw_header.startswith(b"VER2"):
        plain = gta_iv_crypto.decrypt(raw_header)
        encrypted = gta._read_u32(plain, 0) == gta.IMG_MAGIC
        if encrypted:
            header = plain
    if header.startswith(b"VER2") and len(header) >= 8:
        return _ver2(source, header, size)
    if len(header) != 20 or gta._read_u32(header, 0) != gta.IMG_MAGIC:
        raise RemasterError(UNREADABLE_INDEX)
    _, version, count, length, stride, _ = struct.unpack("<IIIIHH", header)
    if (version != 3 or stride != 16 or count > 100_000
            or not count * 17 <= length <= min(size - 20, 16 * 1024 * 1024)):
        raise RemasterError("Nieobsługiwany indeks IMG3.")
    table = source.read(length)
    if encrypted:
        table = gta_iv_crypto.decrypt(table)
    names = table[count * 16:].split(b"\0", count)
    if len(names) != count + 1 or len(table) != length:
        raise RemasterError("Niepełny indeks IMG3.")
    entries = []
    for i, raw in enumerate(names[:-1]):
        flags, kind, sector, blocks, padding = struct.unpack_from("<IIIHH", table, 16 * i)
        name = raw.decode("latin1").lower()
        entries.append(Entry(i, name, sector * BLOCK, blocks * BLOCK, flags, kind, padding,
                             encrypted=encrypted))
    return _validate(entries, 20 + length, size, "IMG3")


def describe_header(data: bytes) -> str:
    if data.startswith(b"VER2"):
        return "VER2"
    for tag in (b"RPF2", b"RPF3", b"RSC\x05"):
        if data.startswith(tag):
            return "inny kontener " + ("RSC5" if tag[-1] == 5 else tag.decode())
    if len(data) < 20:
        return "plik krótszy niż 20 B"
    if not any(data):
        return "zerowy nagłówek"
    plain = gta_iv_crypto.decrypt(data[:20])
    if gta._read_u32(data, 0) == gta.IMG_MAGIC:
        _, version, _, _, stride, _ = struct.unpack("<IIIIHH", data[:20])
        return f"IMG3 v{version}, wpis {stride} B"
    if gta._read_u32(plain, 0) == gta.IMG_MAGIC:
        _, version, _, _, stride, _ = struct.unpack("<IIIIHH", plain[:20])
        return f"IMG3 szyfrowany v{version}, wpis {stride} B"
    _, _, _, _, stride, _ = struct.unpack("<IIIIHH", data[:20])
    if stride == 16:
        return "brak sygnatury IMG3, pole rozmiaru wpisu 16 B"
    return "nieznany nagłówek"


def size_limit(scale, max_size=None):
    if max_size is None:
        return 4096 if scale == 4 else 2048
    if not 1 <= max_size <= 4096:
        raise RemasterError("Wybierz skalę 2× lub 4× i limit do 4096 px.")
    return max_size


def _dimensions(texture, scale, max_size=None):
    max_size = size_limit(scale, max_size)
    if texture.fourcc in gta.BLOCK_BYTES:
        divisor = math.gcd(texture.width, texture.height)
        width, height = texture.width // divisor, texture.height // divisor
        factor = min(divisor * scale, max_size // max(width, height))
        aligned = factor - factor % 4
        if aligned <= divisor:
            raise RemasterError("brak większego rozmiaru DXT o tych samych proporcjach")
        return width * aligned, height * aligned
    factor = min(scale, max_size / max(texture.width, texture.height))
    return max(1, round(texture.width * factor)), max(1, round(texture.height * factor))


def _items(dictionary, structures, scale, max_size=None):
    items = []
    for structure in structures:
        texture = dictionary._texture(structure)
        width, height = _dimensions(texture, scale, max_size)
        levels = dictionary.output_levels(texture, (width, height))
        length = sum(gta._dds_size(max(1, width >> i), max(1, height >> i), texture.fourcc)
                     for i in range(levels))
        items.append((length, texture, width, height, levels))
    items.sort(key=lambda item: -item[0])
    return items


def _layout(dictionary, items):
    count = dictionary.flags & 2047
    sys_pages = (count >> 4) + (count & 15).bit_count()
    for shift in range((dictionary.flags >> 26) & 15, 16):
        page = 4096 << shift
        if items[0][0] > page:
            continue
        offset = (len(dictionary.graphics) + 255) & ~255
        positions = []
        for length, *_ in items:
            if offset % page + length > page:
                offset += page - offset % page
            positions.append(offset)
            offset += (length + 255) & ~255
        pages = (offset + page - 1) // page
        if pages * page + len(dictionary.system) > gta.MAX_WTD_BYTES:
            continue
        if pages <= 127 and pages + sys_pages <= 128:
            flags = (dictionary.flags & 0xC0007FFF) | (pages << 19) | (shift << 26)
            return flags, pages * page, list(zip(positions, items))
    raise RemasterError("przekroczony limit stron RSC5")


def _select(dictionary, scale, skipped, cancel, unknown=None, *, use_materials=True,
            max_size=None, lod_filter=True, tiny_skip=64, resource_name="", path="",
            categories=None, category_stats=None):
    """Return selected addresses, estimated file bytes and output pixels."""
    max_size = size_limit(scale, max_size)
    distant = lod_filter and _is_lod(resource_name, resource=True)
    entries = list(dictionary.entries())
    bindings = materials.bindings(dictionary) if use_materials and dictionary.kind == gta.DRAWABLE else {}
    if use_materials and dictionary.external_materials:
        counts = Counter(name for name, _ in entries)
        bindings = {addr: dictionary.external_materials[name] for name, addr in entries
                    if counts[name] == 1 and name in dictionary.external_materials}
    selected = []
    groups = {}
    seen = set()
    for name, structure in entries:
        gta._check_cancel(cancel)
        category = texture_category(path, resource_name, name)
        reason = _skip(name, ped=categories is not None and category in {"faces", "characters"})
        if structure in bindings:
            reason = materials.classify(name, reason, bindings[structure])
        if structure in seen:
            reason = "powtórzony wpis"
        seen.add(structure)
        if not reason and categories is not None and category not in categories:
            reason = say("category not selected", "niezaznaczona kategoria")
        if not reason and lod_filter and (distant or _is_lod(name)):
            reason = say("LOD texture", "tekstura LOD")
        if not reason:
            try:
                texture = dictionary._texture(structure)
                max_dim = max(texture.width, texture.height)
                if max_dim < tiny_skip:
                    reason = say(f"below {tiny_skip} px", f"poniżej {tiny_skip} px")
                elif max_dim >= max_size:
                    reason = say(f"reached {max_size} px limit", f"osiągnięty limit {max_size} px")
                else:
                    _dimensions(texture, scale, max_size)
            except RemasterError as error:
                reason = str(error)
        if reason:
            if unknown is not None and reason == "nierozpoznane przeznaczenie":
                unknown(name, structure)
            skipped[reason] += 1
        else:
            selected.append(structure)
            groups[structure] = category
    if not selected:
        return [], 0, 0
    items = _items(dictionary, selected, scale, max_size)
    lo, hi = 0, len(items)
    while lo < hi:
        try:
            _, length, _ = _layout(dictionary, items[lo:])
            break
        except RemasterError:
            left, right = lo + 1, hi
            while left < right:
                middle = (left + right) // 2
                try:
                    _layout(dictionary, items[middle:])
                    right = middle
                except RemasterError:
                    left = middle + 1
            lo = left
    if lo:
        skipped["przekroczony limit stron RSC5"] += lo
        selected = [item[1].structure for item in items[lo:]]
    if not selected:
        return [], 0, 0
    raw = length + len(dictionary.system)
    total_pixels = 0
    for _, texture, width, height, _ in items[lo:]:
        total_pixels += width * height
        if category_stats is not None:
            stats = category_stats.setdefault(groups[texture.structure], Counter())
            stats["textures"] += 1
            stats["pixels"] += width * height
    return selected, raw + raw // 100 + 2 * BLOCK, total_pixels


def dictionaries(source, suffix, size, issues, cancel, other=None, *, index=None):
    if index is None:
        index = _index(source, suffix, size)
    counts = Counter(e.name for e in index)
    models = {e.name[:-4]: e for e in index if e.kind == gta.DRAWABLE
              and e.name.endswith(".wdr") and counts[e.name] == 1}
    for entry in index:
        gta._check_cancel(cancel)
        if entry.start:
            extension = "." + entry.name.rsplit(".", 1)[-1]
            if extension not in KINDS:
                if other is not None:
                    other[extension if re.fullmatch(r"\.[a-z0-9]{1,8}", extension) else "inne"] += 1
                continue
            if entry.kind != KINDS[extension]:
                issues["nieobsługiwany typ wpisu IMG"] += 1
                continue
        try:
            dictionary = entry.read(source)
        except RemasterError as error:
            issues[str(error)] += 1
            continue
        if entry.name.endswith(".wtd") and counts[entry.name] == 1 and entry.name[:-4] in models:
            try:
                model = models[entry.name[:-4]].read(source)
                dictionary.external_materials = materials.external_bindings(model)
                del model
            except RemasterError:
                pass
        yield entry, dictionary


def inspect(path, scale, skipped, issues, cancel, max_size=None, lod_filter=True, tiny_skip=64,
            *, categories=None, category_stats=None, relative_path=None):
    estimate = path.stat().st_size
    changes = {}
    total_pixels = 0
    with path.open("rb") as source:
        for entry, dictionary in dictionaries(source, path.suffix.lower(), estimate, issues, cancel):
            try:
                selected, maximum, pixels = _select(
                    dictionary, scale, skipped, cancel, max_size=max_size, lod_filter=lod_filter,
                    tiny_skip=tiny_skip, resource_name=entry.name or path.name, path=relative_path or path,
                    categories=categories, category_stats=category_stats)
                total_pixels += pixels
            except RemasterError as error:
                gta._check_cancel(cancel)
                issues[str(error)] += 1
                continue
            if selected:
                changes[entry.index] = selected
                estimate += maximum - entry.length
    return changes, estimate, total_pixels


def _rewrite(dictionary, selected, scale, cancel, advance, max_size=None):
    flags, length, layout = _layout(dictionary, _items(dictionary, selected, scale, max_size))
    system = bytearray(dictionary.system)
    graphics = bytearray(length)
    graphics[:len(dictionary.graphics)] = dictionary.graphics
    for offset, (size, texture, width, height, levels) in layout:
        gta._check_cancel(cancel)
        with _LARGE if width * height > 2048 * 2048 else nullcontext():
            image = gta._decode_dds(dictionary.pixels(texture), texture.width, texture.height, texture.fourcc)
            resized = upscale(image, (width, height))
            pixels = gta._encode_dds(resized, texture.fourcc, levels, cancel)
        if len(pixels) != size:
            raise RemasterError("Nieprawidłowy rozmiar mipmap GTA IV.")
        graphics[offset:offset + size] = pixels
        struct.pack_into("<HH", system, texture.structure + 28, width, height)
        stride = gta._dds_size(width, height, texture.fourcc) // height
        struct.pack_into("<H", system, texture.structure + 36, stride)
        system[texture.structure + 39] = levels
        struct.pack_into("<I", system, texture.pointer, gta.GRAPHICS_BASE + offset)
        del image, resized, pixels
        advance(width * height)
    header = struct.pack("<4sII", b"RSC\x05", dictionary.kind, flags)
    output = header + zlib.compress(system + graphics)
    check = gta._Dictionary.read(output, dictionary.kind)
    if check.system != system or check.graphics != graphics:
        raise RemasterError("Błąd weryfikacji stron RSC5.")
    for offset, (size, texture, width, height, levels) in layout:
        actual = check._texture(texture.structure)
        if ((actual.width, actual.height, actual.levels, actual.fourcc) != (width, height, levels, texture.fourcc)
                or check.pixels(actual) != graphics[offset:offset + size]):
            raise RemasterError("Błąd weryfikacji tekstury po zapisie.")
    return output


def _copy(source, output, length, cancel):
    while length:
        gta._check_cancel(cancel)
        data = source.read(min(length, 1024 * 1024))
        if not data:
            raise RemasterError("Plik GTA IV został skrócony podczas pracy.")
        output.write(data)
        length -= len(data)


def _rewritten(path, entries, changes, scale, cancel, advance, max_size=None):
    """New resources in archive order. Several are prepared at the same time."""
    with path.open("rb") as source, ThreadPoolExecutor(WORKERS) as pool:
        waiting = deque()
        try:
            for entry in entries:
                if entry.index not in changes:
                    continue
                gta._check_cancel(cancel)
                waiting.append(pool.submit(_rewrite, entry.read(source), changes[entry.index],
                                           scale, cancel, advance, max_size))
                if len(waiting) > WORKERS:
                    yield waiting.popleft().result()
            while waiting:
                yield waiting.popleft().result()
        finally:
            pool.shutdown(cancel_futures=True)


def rebuild(path, target, changes, scale, cancel, advance, max_size=None):
    suffix = path.suffix.lower()
    size = path.stat().st_size
    with path.open("rb") as source:
        entries = _index(source, suffix, size)
    with (path.open("rb") as source, target.open("x+b") as output,
          closing(_rewritten(path, entries, changes, scale, cancel, advance, max_size)) as results):
        encrypted = any(entry.encrypted for entry in entries)
        source.seek(0)
        if encrypted:
            # work on a readable index, it is encrypted again below; the textures themselves are not encrypted
            header = gta_iv_crypto.decrypt(source.read(20))
            table = source.read(gta._read_u32(header, 12))
            output.write(header + gta_iv_crypto.decrypt(table))
        expected = {}
        for entry in entries:
            gta._check_cancel(cancel)
            _copy(source, output, entry.start - source.tell(), cancel)
            start = output.tell()
            if entry.index in changes:
                data = next(results)
                padding = -len(data) % BLOCK if entry.start else 0
                output.write(data)
                output.write(bytes(padding))
                digest = hashlib.sha256(data)
                if entry.ver2:
                    digest.update(bytes(padding))
                expected[entry.index] = digest.digest()
                if entry.start:
                    flags = gta._read_u32(data, 8) | 0xC0000000
                    end = output.tell()
                    blocks = (end - start) // BLOCK
                    if entry.ver2:
                        output.seek(8 + 32 * entry.index)
                        sizes = (0, blocks) if entry.stored_size else (blocks, 0)
                        output.write(struct.pack("<IHH", start // BLOCK, *sizes))
                    else:
                        output.seek(20 + 16 * entry.index)
                        output.write(struct.pack("<IIIHH", flags, entry.kind, start // BLOCK,
                                                 blocks, (entry.padding & 0xF800) | 0x2000 | padding))
                    output.seek(end)
                source.seek(entry.start + entry.length)
            else:
                _copy(source, output, entry.length, cancel)
                if start != entry.start:
                    end = output.tell()
                    output.seek(8 + 32 * entry.index if entry.ver2 else 28 + 16 * entry.index)
                    output.write(struct.pack("<I", start // BLOCK))
                    output.seek(end)
        _copy(source, output, size - source.tell(), cancel)
        if encrypted:
            end = output.tell()
            output.seek(0)
            header = output.read(20)
            table = output.read(gta._read_u32(header, 12))
            output.seek(0)
            output.write(gta_iv_crypto.encrypt(header) + gta_iv_crypto.encrypt(table))
            output.seek(end)
        written = _index(output, suffix, output.tell())
        if (len(expected) != len(changes) or len(written) != len(entries)
                or encrypted != any(entry.encrypted for entry in written)):
            raise RemasterError("Niepełny wynik przebudowy GTA IV.")
        for old, new in zip(entries, written):
            gta._check_cancel(cancel)
            if (old.index, old.name, old.kind) != (new.index, new.name, new.kind):
                raise RemasterError("Nieprawidłowy indeks po przebudowie IMG.")
            output.seek(new.start)
            if new.index in expected:
                data = output.read(new.length - (new.padding & 2047))
                if hashlib.sha256(data).digest() != expected[new.index]:
                    raise RemasterError("Uszkodzony zasób po przebudowie.")
                new.read(output)
            else:
                source.seek(old.start)
                remaining = old.length
                while remaining:
                    gta._check_cancel(cancel)
                    chunk = min(remaining, 1024 * 1024)
                    if source.read(chunk) != output.read(chunk):
                        raise RemasterError("Zmieniono zawartość pomijanego wpisu IMG.")
                    remaining -= chunk
