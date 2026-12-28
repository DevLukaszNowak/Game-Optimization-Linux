from __future__ import annotations

import base64
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, field
import fcntl
from io import BytesIO
from pathlib import Path
import re
import time

from PIL import Image

from . import gta_iv_archives as archives
from . import gta_iv_batch as batch
from . import gta_iv_remaster as gta
from .texture_remaster import RemasterError

ENVIRONMENT = re.compile(rb"road|asphalt|pav(e|ing)|tarmac|sidewalk|kerb|curb|street|concrete|brick|"
                         rb"wall|facad|window|building|roof|shop|door|sign(?!al)|billboard|poster|store|garage")
TECHNICAL = re.compile(rb"(?:\dn|nrm|nrml|_ns|_norm|_msk|_spc|_dudv)\d*$")
VEHICLE = re.compile(rb"vehicl|taxi|cabby|sedan|banshee|(?:^|_)car(?:_|\d|$)")
NON_SCENERY = re.compile(rb"^(?:radar_|hud_|[fm]_[ymoa]_)")
RADIO_HUD = re.compile(r"(?:tlad/|tbogt/)?pc/textures/radio_hud(?:_colored(?:_eflc)?)?\.wtd")


@dataclass
class Inventory:
    rejected: Counter = field(default_factory=Counter)
    resources: Counter = field(default_factory=Counter)
    other: Counter = field(default_factory=Counter)
    candidates: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    eligible: int = 0
    candidate_count: int = 0
    example: dict = field(default_factory=dict)
    score: int = -100
    rejected_archives: int = 0
    img_changes: int = 0
    radio_changes: int = 0
    unreadable_maps: int = 0

    @property
    def total(self):
        return self.eligible + self.rejected.total()

    def add(self, part):
        self.rejected.update(part.rejected)
        self.resources.update(part.resources)
        self.other.update(part.other)
        self.candidate_count += part.candidate_count
        self.candidates = (self.candidates + part.candidates)[:5]
        self.eligible += part.eligible
        self.changes.extend(part.changes)
        if part.score > self.score:
            self.example, self.score = part.example, part.score


def _thumbnail(dictionary, texture):
    image = gta._decode_dds(dictionary.pixels(texture), texture.width, texture.height, texture.fourcc)
    image.thumbnail((360, 200), Image.Resampling.LANCZOS)
    output = BytesIO()
    image.save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _rank(path, entry, name):
    path = path.lower()
    known = (path == "/".join(gta.SIGN_ARCHIVE) and entry.name == gta.SIGN_MODEL)
    if known and name == gta.SIGN_TEXTURE:
        return 100, gta.SIGN_HINT
    if known and name == b"am_metaldoor1":
        return 90, gta.SAMPLE_HINTS["metal"]
    if path == "/".join(gta.WTD_PATH) and name == gta.SAMPLE_TEXTURE:
        return 30, gta.SAMPLE_HINT
    if RADIO_HUD.fullmatch(path):
        score = 10 if path.startswith("pc/") else -5
        return score, "W samochodzie zmień stację radiową i porównaj jej logo z miniaturą."
    score = -50 if name.startswith((b"test_", b"dummy_")) else 0
    if not NON_SCENERY.match(name) and (ENVIRONMENT.search(name) or VEHICLE.search(name)):
        score = 40
    if "brook_s3" in path or b"hove" in name:
        score += 20
    if path.startswith(("tlad/", "tbogt/")):
        score -= 15
    return score, "Pliki nie wskazują dokładnego miejsca. Porównaj ten wzór z obrazem w grze."


def _compare(part, path, entry, before, after, cancel):
    identities = list(before.entries())
    if identities != list(after.entries()):
        raise RemasterError("Niezgodna kolejność tekstur w słowniku.")
    location = f"{path} → {entry.name}" if entry.name else path
    seen = set()
    for name, structure in identities:
        gta._check_cancel(cancel)
        if structure in seen:
            continue
        seen.add(structure)
        dimensions_at = structure + 0x1C
        if before.system[dimensions_at:dimensions_at + 4] == after.system[dimensions_at:dimensions_at + 4]:
            continue
        old = before._texture(structure)
        new = after._texture(structure)
        if (old.fourcc != new.fourcc or new.width < old.width or new.height < old.height
                or before.pixels(old) == after.pixels(new)):
            raise RemasterError("Nie można potwierdzić skalowania tekstury.")
        dimensions = f"{old.width} × {old.height} → {new.width} × {new.height} px"
        label = name.decode("utf-8", "replace")
        part.changes.append(f"{label} · {dimensions} · {location}")
        score, hint = _rank(path, entry, name)
        if score > part.score and not TECHNICAL.search(name):
            try:
                thumbnail = _thumbnail(after, new)
            except (OSError, ValueError):
                continue
            part.score = score
            part.example = dict(name=label, path=location, dimensions=dimensions, hint=hint, thumbnail=thumbnail)


def _potential(part, dictionary, name, structure):
    if NON_SCENERY.match(name) or not ENVIRONMENT.search(name) or TECHNICAL.search(name):
        return
    try:
        texture = dictionary._texture(structure)
    except RemasterError:
        return
    if max(texture.width, texture.height) < 4096:
        part.candidate_count += 1
        if len(part.candidates) < 5:
            part.candidates.append(name.decode("utf-8", "replace"))


def _fingerprint(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_size


def _inventory(path, original, current, scale, cancel, options):
    part = Inventory()
    suffix = Path(path).suffix.lower()
    with ExitStack() as stack:
        source = stack.enter_context(original.open("rb"))
        if current:
            installed = stack.enter_context(current.open("rb"))
            index = {e.index: e for e in archives._index(installed, suffix, current.stat().st_size)}
        entries = archives.dictionaries(source, suffix, original.stat().st_size, part.resources, cancel, part.other)
        for entry, dictionary in entries:
            def unknown(name, structure, current_dictionary=dictionary):
                _potential(part, current_dictionary, name, structure)

            try:
                selected, _, _ = archives._select(
                    dictionary, scale, part.rejected, cancel, unknown, path=path,
                    resource_name=entry.name or path, **options)
            except RemasterError as error:
                gta._check_cancel(cancel)
                part.resources[str(error)] += 1
                continue
            part.eligible += len(selected)
            if current:
                target = index.get(entry.index)
                if not target or (target.name, target.kind) != (entry.name, entry.kind):
                    raise RemasterError("Niezgodne wpisy IMG.")
                _compare(part, path, entry, dictionary, target.read(installed), cancel)
    return part


def _verify(directory, name, backup, record, scale, cancel, options):
    if backup.is_symlink() or not backup.is_file():
        raise RemasterError("brak oryginalnej kopii")
    stamp = _fingerprint(backup)
    if batch._hash(backup, cancel) != record["before"]:
        raise RemasterError("niezgodna suma kopii zapasowej")
    issue = ""
    current = None
    try:
        path = batch._target(directory, name)
        installed_stamp = _fingerprint(path)
        digest = batch._hash(path, cancel)
        if digest == record["after"]:
            current = path
        elif digest == record["before"]:
            issue = "w grze jest oryginał"
        else:
            issue = "plik zmieniono po remasterze"
    except (OSError, RemasterError) as error:
        gta._check_cancel(cancel)
        issue = str(error)
    part = _inventory(name, backup, current, scale, cancel, options)
    if stamp != _fingerprint(backup) or (current and installed_stamp != _fingerprint(current)):
        raise RemasterError("plik zmienił się podczas odczytu")
    return part, issue


def _lines(counter):
    return "\n".join(f"{count} × {reason}" for reason, count in counter.most_common())


def _coverage(stats, unreadable):
    parts = []
    if stats.unreadable_maps:
        parts.append(f"Archiwa map bez czytelnego indeksu IMG3 — {stats.unreadable_maps}. "
                     "Żeby objąć te fragmenty miasta, trzeba najpierw odczytać indeksy archiwów.")
    if unreadable:
        parts.append(f"Nieodczytane archiwa IMG — {unreadable}. Liczba tekstur w nich pozostaje nieznana.")
    if stats.rejected:
        reason, count = stats.rejected.most_common(1)[0]
        parts.append(f"Najczęstszy powód w odczytanych słownikach — {reason} ({count}).")
    if stats.candidate_count:
        parts.append(f"Nazwy sugerujące elementy otoczenia wśród pominiętych — {stats.candidate_count} "
                     f"(np. {', '.join(stats.candidates)}). Można rozszerzyć wybór po sprawdzeniu, "
                     "czy materiały modeli używają tych tekstur jako koloru. Maski i mapy normalnych pozostają wykluczone.")
    elif stats.rejected:
        parts.append("Same nazwy nie uzasadniają dodania kolejnych tekstur otoczenia. "
                     "Trzeba sprawdzić, które materiały wykorzystują je jako kolor.")
    if stats.rejected["przekroczony limit stron RSC5"]:
        parts.append("Część tekstur nie mieści się w zasobie RSC5 po powiększeniu.")
    return " ".join(parts) or "W odczytanych słownikach nie znaleziono odrzuconych tekstur."


def _summarize(summary, stats, files, missing, warnings, excluded, archive_reasons, img_count, unreadable):
    planned = summary.get("eligible")
    old = re.match(r"(\d+) z (\d+) ", summary.get("summary", ""))
    total = summary.get("total", int(old[2]) if old else stats.total)
    if planned is None and old:
        planned = int(old[1])
    count = len(stats.changes)
    headline = f"Potwierdzone zapisy tekstur — {count}"
    if planned is not None:
        headline = f"Potwierdzono zapis {count} z {planned} wybranych tekstur"
        if count != planned:
            warnings.append("Nie udało się potwierdzić całego wyniku ze skanu.")
    rejected = stats.rejected.total()
    explanation = (f"{total} to liczba wpisów tekstur w odczytanych słownikach WTD i WDR. "
                   "Powtórzenia liczą się osobno. Licznik pomija zawartość nieodczytanych archiwów. "
                   "GameOpti sprawdza sumy SHA-256 i porównuje tekstury z kopiami. "
                   "Gra może wczytać inną wersję z moda.")
    if not old and "total" not in summary:
        explanation += " Licznik odtworzono z dostępnych plików."
    if total != stats.total or (planned is not None and planned != stats.eligible):
        warnings.append(f"Ponowny odczyt dał {stats.eligible} z {stats.total}. "
                        "Zawartość instalacji lub dostępność plików mogła się zmienić.")
    previous = summary.get("skipped", "").split("\n")[0]
    reasons = f"Odrzucone tekstury po odczycie — {rejected} z {stats.total}"
    if stats.rejected:
        reasons += "\n" + _lines(stats.rejected)
    if previous.startswith("Pominięte tekstury") and previous != "Pominięte tekstury — " + ", ".join(
            f"{k} ({v})" for k, v in stats.rejected.most_common()):
        reasons += "\nWynik pierwotnego skanu · " + previous
    readable_archives = max(0, img_count - len(excluded))
    archive_summary = (f"IMG pominięte w całości — {len(excluded)} z {img_count}\n"
                       f"IMG z odczytanymi teksturami — {readable_archives} z {img_count}")
    if archive_reasons:
        archive_summary += "\n" + _lines(archive_reasons)
    if stats.rejected_archives:
        archive_summary += f"\nIMG, w których odrzucono wszystkie odczytane tekstury — {stats.rejected_archives}"
    resources = []
    if stats.resources:
        resources.append("Pominięte zasoby WTD i WDR\n" + _lines(stats.resources))
    if stats.other:
        resources.append("Inne typy wpisów IMG, poza licznikiem tekstur\n" + _lines(stats.other))
    if missing:
        resources.append("Pozostałe pominięcia\n" + _lines(missing))
    counts = (f"Potwierdzone zmiany w IMG — {stats.img_changes}. Grafiki radia — {stats.radio_changes}. "
              f"Odczytane wpisy — {stats.total}, odrzucone — {rejected}. "
              f"IMG pominięte w całości — {len(excluded)} z {img_count}.")
    return dict(headline=headline, explanation=explanation, counts=counts, warning="\n".join(warnings),
                reasons=reasons, archiveSummary=archive_summary, resources="\n".join(resources),
                coverage=_coverage(stats, unreadable), archives=excluded, files=files,
                textures=stats.changes, example=stats.example, confirmed=count, total=total,
                rejected=dict(stats.rejected), readTotal=stats.total, rejectedTotal=rejected,
                imgChanges=stats.img_changes, radioChanges=stats.radio_changes,
                archiveCount=img_count, readableArchives=readable_archives,
                excludedArchives=len(excluded))


def _collect(directory, workdir, data, cancel, update):
    summary = data["summary"]
    options = batch.selection_options(summary)
    scale = summary.get("scanScale")
    warnings = []
    if scale not in (2, 4):
        scale = 2
        warnings.append("Brak zapisanej skali. Do oceny limitów przyjęto 2×.")
    if data["phase"] != "installed":
        warnings.append("Instalacja lub cofanie nie zostały zakończone. Raport pokazuje aktualny stan plików.")
    recorded = {item["path"]: (i, item) for i, item in enumerate(data["files"])}
    stats = Inventory()
    files, excluded = [], []
    missing, archive_reasons = Counter(), Counter()
    paths = sorted(set(batch._candidates(directory, missing, cancel)) | recorded.keys())
    started = time.monotonic()
    img_count = unreadable = 0
    for i, name in enumerate(paths):
        gta._check_cancel(cancel)
        batch._progress(update, started, i, len(paths), name, "Odczyt raportu")
        is_img = name.lower().endswith(".img")
        img_count += is_img
        try:
            if name in recorded:
                index, record = recorded[name]
                backup = workdir / data["stage"] / record.get("backup", f"{index}.bak")
                part, issue = _verify(directory, name, backup, record, scale, cancel, options)
                if issue:
                    warnings.append(f"{name} — {issue}.")
                files.append(f"{name} · " + (issue if issue else f"zmienione tekstury — {len(part.changes)}"))
            else:
                source = batch._target(directory, name)
                part = _inventory(name, source, None, scale, cancel, options)
        except (OSError, RemasterError) as error:
            gta._check_cancel(cancel)
            if name in recorded:
                files.append(f"{name} · niepotwierdzony — {error}")
                warnings.append(f"{name} — {error}.")
            if is_img:
                excluded.append(f"{name} · {error}")
                archive_reasons[str(error)] += 1
                unreadable += 1
                if "/maps/" in name.lower() and str(error) == archives.UNREADABLE_INDEX:
                    stats.unreadable_maps += 1
            elif name not in recorded:
                missing[str(error)] += 1
            continue
        if is_img:
            stats.img_changes += len(part.changes)
        elif RADIO_HUD.fullmatch(name.lower()):
            stats.radio_changes += len(part.changes)
        if is_img and not part.total:
            reason = "brak odczytanych słowników WTD/WDR" if part.resources else "brak tekstur WTD/WDR"
            excluded.append(f"{name} · {reason}")
            archive_reasons[reason] += 1
        elif is_img and not part.eligible:
            stats.rejected_archives += 1
        stats.add(part)
    gta._check_cancel(cancel)
    return _summarize(summary, stats, files, missing, warnings, excluded, archive_reasons, img_count, unreadable)


def read(root, workdir, cancel, update):
    directory, _ = gta._game_directory(root)
    lock_path = workdir / "gta-iv.lock"
    with (lock_path if lock_path.exists() else workdir / batch.JOURNAL).open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RemasterError("Inna operacja GTA IV jest w toku.") from error
        data = batch._load(workdir)
        if not data or data["phase"] == "ready" or data["directory"] != str(directory):
            raise RemasterError("Brak dziennika instalacji dla tej kopii GTA IV.")
        return _collect(directory, workdir, data, cancel, update)
