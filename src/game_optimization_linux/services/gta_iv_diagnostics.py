from __future__ import annotations

import base64
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, field
import fcntl
from io import BytesIO
from pathlib import Path
import time

from PIL import Image

from . import gta_iv_archives as archives
from . import gta_iv_batch as batch
from . import gta_iv_materials as materials
from . import gta_iv_remaster as gta
from . import gta_iv_report as report
from .texture_remaster import RemasterError
from .texture_upscale import upscale

FACADE = b"am_ho10_laundromat"
HOVE = "/".join(gta.SIGN_ARCHIVE)
HINT = ("Hove Beach, Tulsa Street między Mohawk Avenue a Oneida Avenue. "
        "Stań twarzą do wejścia do Perestroiki. Około 14 m w prawo szukaj witryny "
        "z czerwonym napisem LAUNDROMAT. Odległość oszacowano z modelu.")


def _header(data):
    return archives.describe_header(data)


def _png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _preview(dictionary, texture, scale, path, cancel, max_size):
    before = gta._decode_dds(dictionary.pixels(texture), texture.width, texture.height, texture.fourcc)
    size = archives._dimensions(texture, scale, max_size)
    enlarged = upscale(before, size)
    gta._check_cancel(cancel)
    encoded = gta._encode_dds(enlarged, texture.fourcc, 1, cancel)
    after = gta._decode_dds(encoded, *size, texture.fourcc)
    region = (0.0, 0.0, 1.0, 0.56)
    def crop(image):
        return image.crop(tuple(round(v * image.size[i % 2]) for i, v in enumerate(region)))
    detail = crop(after)
    original = crop(before).resize(detail.size, Image.Resampling.NEAREST)
    return dict(name=FACADE.decode(), path=path, hint=HINT,
                dimensions=f"{texture.width} × {texture.height} → {size[0]} × {size[1]} px · fragment fasady",
                before=_png(original), after=_png(detail))


@dataclass
class FileStats:
    variant: str = ""
    index_read: bool = False
    entries: int = 0
    selected: int = 0
    environment: int = 0
    radio: int = 0
    by_material: int = 0
    rejected: Counter = field(default_factory=Counter)
    issues: Counter = field(default_factory=Counter)
    example: dict = field(default_factory=dict)

    @property
    def total(self):
        return self.selected + self.rejected.total()


def _inspect(name, path, scale, cancel, stats, options):
    suffix = Path(name).suffix.lower()
    size = path.stat().st_size
    with path.open("rb") as source:
        if suffix == ".img":
            stats.variant = _header(source.read(20))
        index = archives._index(source, suffix, size)
        stats.index_read = True
        stats.entries = len(index)
        for entry, dictionary in archives.dictionaries(source, suffix, size, stats.issues, cancel, index=index):
            try:
                selected, _, _ = archives._select(
                    dictionary, scale, stats.rejected, cancel, path=name,
                    resource_name=entry.name or name, **options)
            except RemasterError as error:
                gta._check_cancel(cancel)
                stats.issues[str(error)] += 1
                continue
            remaining = set(selected)
            stats.selected += len(remaining)
            if report.RADIO_HUD.fullmatch(name.lower()) or Path(entry.name).name.startswith("radio_hud"):
                stats.radio += len(remaining)
                continue
            for label, address in dictionary.entries():
                if address not in remaining:
                    continue
                remaining.remove(address)
                if materials.scenery(label):
                    stats.environment += 1
                if archives._skip(label) == "nierozpoznane przeznaczenie":
                    stats.by_material += 1
                if label != FACADE:
                    continue
                location = name.lower()
                if ((location == HOVE and entry.name == gta.SIGN_MODEL)
                        or location == HOVE + "/" + gta.SIGN_MODEL):
                    source_name = name + (" → " + entry.name if entry.name else "")
                    try:
                        stats.example = _preview(dictionary, dictionary._texture(address), scale,
                                                 source_name, cancel, options["max_size"])
                    except (RemasterError, OSError, ValueError):
                        gta._check_cancel(cancel)
                        stats.issues["błąd podglądu"] += 1


def _original(directory, name, backups, cancel):
    current = batch._target(directory, name)
    if name not in backups:
        return current
    backup, record = backups[name]
    digest = batch._hash(current, cancel)
    if digest == record["before"]:
        return current
    if digest != record["after"]:
        raise RemasterError("konflikt po instalacji")
    if backup.is_symlink() or not backup.is_file() or batch._hash(backup, cancel) != record["before"]:
        raise RemasterError("niepotwierdzona kopia")
    return backup


def _map(name):
    return name.lower().endswith(".img") and "maps" in Path(name.lower()).parts


def _order(name):
    return (name.lower() != HOVE, not _map(name), not name.lower().endswith(".img"), name.lower())


def _collect(directory, backups, scale, cancel, update, options):
    traversal, variants, issues, rejected = Counter(), Counter(), Counter(), Counter()
    paths = sorted(set(batch._candidates(directory, traversal, cancel)) | backups.keys(), key=_order)
    rows = []
    example = {}
    maps = read_maps = old_skipped = gained = total_img = read_img = 0
    gained_with_textures = map_environment = 0
    selected = selected_img = environment = radio = by_material = used_backups = 0
    started = time.monotonic()
    for i, name in enumerate(paths):
        gta._check_cancel(cancel)
        batch._progress(update, started, i, len(paths), name, "Diagnostyka IMG")
        stats = FileStats()
        size = "?"
        error = ""
        try:
            path = _original(directory, name, backups, cancel)
            stamp = report._fingerprint(path)
            size = stamp[-1]
            _inspect(name, path, scale, cancel, stats, options)
            if stamp != report._fingerprint(path):
                raise RemasterError("plik zmienił się w czasie odczytu")
            used_backups += path != directory / name
        except (OSError, RemasterError) as exc:
            gta._check_cancel(cancel)
            if isinstance(exc, OSError):
                error = "błąd odczytu"
            elif str(exc).startswith("Konflikt pliku "):
                error = "konflikt ścieżki lub dowiązania"
            else:
                error = str(exc)
            stats = FileStats(variant=stats.variant)
            stats.issues[error] += 1
        issues.update(stats.issues)
        rejected.update(stats.rejected)
        selected += stats.selected
        environment += stats.environment
        radio += stats.radio
        by_material += stats.by_material
        example = example or stats.example
        if not name.lower().endswith(".img"):
            continue
        total_img += 1
        read_img += stats.index_read
        selected_img += stats.selected
        variant = stats.variant or "niedostępny"
        variants[variant] += 1
        if _map(name):
            maps += 1
            read_maps += stats.index_read
            old_skipped += not stats.index_read or variant == "VER2"
            gained += stats.index_read and variant == "VER2"
            gained_with_textures += variant == "VER2" and stats.total > 0
            map_environment += stats.environment
        safe_name = "".join(c if c.isprintable() else "?" for c in name)
        detail = error or (f"wpisy {stats.entries}, tekstury {stats.total}, do ulepszenia {stats.selected}, "
                           f"otoczenie {stats.environment}, radio {stats.radio}")
        rows.append(f"{safe_name} | {size} B | {variant} | {detail}")
    gta._check_cancel(cancel)
    summary = [f"Archiwa map — odczytane indeksy {read_maps}/{maps}." if maps else "Nie znaleziono archiwów map."]
    if old_skipped:
        summary.append(f"Z wcześniej pomijanych map odczytano {gained}/{old_skipped} indeksów. "
                       f"Archiwa z odczytanymi teksturami w tej grupie — {gained_with_textures}.")
    summary.extend([
        f"IMG — odczytane indeksy {read_img}/{total_img}. Tekstury do ulepszenia w IMG — {selected_img}.",
        f"Razem do ulepszenia przy {scale}× — {selected} tekstur. Grafiki radia — {radio}.",
        f"Rozpoznane tekstury otoczenia — {environment}, w tym w IMG map — {map_environment}.",
        f"Nieznane wcześniej tekstury zakwalifikowane dzięki materiałom modeli — {by_material}.",
    ])
    if not example:
        summary.append("Nie potwierdzono fasady pralni w brook_s3.img. Brak podglądu z tej instalacji.")
    else:
        summary.append("Podgląd filtra CPU powstał w pamięci. Pliki gry pozostają bez zmian.")
    lines = ["GameOpti • GTA IV • diagnostyka IMG • raport v1", *summary,
             "Porównanie obu czytników na tych samych plikach. Liczba sprawdzonych kopii sprzed instalacji — "
             + str(used_backups) + ".",
             "Otoczenie obejmuje rozpoznane nazwy tekstur zakwalifikowanych do zapisu. "
             "Rozpoznanie po materiale może dotyczyć również otoczenia.",
             f"Pominięte katalogi, dowiązania i błędy przejścia — {traversal.total()}."]
    if example:
        lines.extend([example["name"], example["path"], example["dimensions"], example["hint"]])
    for title, counter in (("Nagłówki IMG", variants), ("Odrzucone tekstury", rejected),
                           ("Pominięte pliki i zasoby", issues)):
        if counter:
            lines.extend(["", title, report._lines(counter)])
    lines.extend(["", "Archiwa IMG • najpierw mapy", *rows])
    return dict(summary="\n".join(summary), text="\n".join(lines), example=example,
                newMaps=gained, previouslySkippedMaps=old_skipped, readMaps=read_maps,
                environment=environment, radio=radio, byMaterial=by_material, eligible=selected)


def read(root, workdir, scale, cancel, update, *, max_size=None, lod_filter=True, tiny_skip=64, categories=None):
    if scale not in (2, 4):
        raise RemasterError("Wybierz skalę 2× lub 4×.")
    directory, _ = gta._game_directory(root)
    with ExitStack() as stack:
        lock_path = workdir / "gta-iv.lock"
        if not lock_path.exists():
            lock_path = workdir / batch.JOURNAL
        if lock_path.exists():
            lock = stack.enter_context(lock_path.open("rb"))
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RemasterError("Inna operacja GTA IV jest w toku.") from exc
        journal = batch._load(workdir)
        if journal:
            options = batch.selection_options(journal["summary"])
            scale = journal["summary"].get("scanScale", scale)
        else:
            options = dict(max_size=max_size, lod_filter=lod_filter, tiny_skip=tiny_skip,
                           categories=archives.category_selection(categories))
        backups = {}
        if journal and journal["phase"] != "ready":
            if journal["directory"] != str(directory):
                raise RemasterError("Dziennik dotyczy innej instalacji.")
            stage = workdir / journal["stage"]
            backups = {item["path"]: (batch._stage_file(stage, item, i, True), item)
                       for i, item in enumerate(journal["files"])}
        return _collect(directory, backups, scale, cancel, update, options)
