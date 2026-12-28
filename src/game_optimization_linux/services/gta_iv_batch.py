from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from threading import Lock
import time

from . import gta_iv_archives as archives
from . import gta_iv_remaster as gta
from .texture_remaster import RemasterError, sha256
from .remaster_text import say

JOURNAL = "gta-batch.json"
MOD_DIRS = {"update", "mods", "modloader", "plugins", "scripts", "backup", "backups"}
MIB = 1024 * 1024


@contextmanager
def _locked(workdir):
    workdir.mkdir(parents=True, exist_ok=True)
    with (workdir / "gta-iv.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RemasterError("Inna operacja GTA IV jest w toku.") from error
        yield


def _load(workdir):
    file = workdir / JOURNAL
    if not file.exists():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(data["summary"], dict) or not data["files"] or not isinstance(data["directory"], str):
            raise ValueError
        for item in data["files"]:
            if (not isinstance(item["path"], str) or not isinstance(item["size"], int)
                    or not isinstance(item["outputSize"], int)
                    or not all(re.fullmatch("[a-f0-9]{64}", item[field]) for field in ("before", "after"))):
                raise ValueError
            for field, suffix in (("backup", "bak"), ("output", "new")):
                if field in item and not isinstance(item[field], str):
                    raise ValueError
                if field in item and not re.fullmatch(rf"[0-9]+\.{suffix}", item[field]):
                    raise ValueError
        if data["phase"] not in {"ready", "installing", "installed", "restoring"}:
            raise ValueError
        if not re.fullmatch(r"batch-[a-z0-9_]{8}", data["stage"]):
            raise ValueError
    except (ValueError, KeyError, TypeError) as error:
        raise RemasterError("Nie można odczytać dziennika remasteru GTA IV. Zachowano kopie.") from error
    if (workdir / data["stage"]).is_symlink():
        raise RemasterError("Nieprawidłowy zapis remasteru GTA IV.")
    return data


def _cleanup_orphan_stages(workdir, active=""):
    for stage in workdir.glob("batch-*"):
        if (stage.name == active or not re.fullmatch(r"batch-[a-z0-9_]{8}", stage.name)
                or stage.is_symlink() or not stage.is_dir()):
            continue
        # A missing journal is not proof that the original backups are redundant.
        if all(re.fullmatch(r"[0-9]+\.new", p.name) and p.is_file() for p in stage.iterdir()):
            shutil.rmtree(stage, ignore_errors=True)


def state(workdir):
    data = _load(workdir)
    if not data:
        return {}
    ready = data["phase"] == "ready"
    message = {
        "ready": "Wynik jest gotowy.",
        "installed": "Remaster jest zainstalowany.",
        "installing": "Instalację przerwano. Cofnij remaster, aby odtworzyć pliki.",
        "restoring": "Dokończ cofanie remasteru.",
    }
    result = dict(data["summary"], status="batchReady" if ready else "batchInstalled",
                  message=message[data["phase"]], progress=100, improved=0)
    if not ready:
        # Keep the original selection in the journal for verification and rollback.
        count = result.get("eligible", 0) if data["phase"] == "installed" else 0
        result.update(eligible=0, improved=count, space="", skipped="", warnings="", timeEstimate="",
                      categoryStats={}, summary=say(f"Textures improved: {count}",
                                                    f"Ulepszone tekstury: {count}") if count else "")
    return result


def _target(directory, name):
    path = directory / name
    if (Path(name).is_absolute() or ".." in Path(name).parts or path.resolve() != path
            or path.suffix.lower() not in {".img", ".wtd", ".wdr"}
            or not path.is_file() or path.stat().st_nlink != 1):
        raise RemasterError(f"Konflikt pliku {name}. Sprawdź ścieżkę i dowiązania.")
    return path


def _hash(path, cancel):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(MIB):
            gta._check_cancel(cancel)
            digest.update(chunk)
    return digest.hexdigest()


def _describe(size):
    if size >= 1024 * MIB:
        return f"{size / (1024 * MIB):.2f} GiB"
    return f"{(size + MIB - 1) // MIB} MiB"


def _space(files, workdir, directory, phase):
    work = 4 * MIB
    volumes = {}
    for item in files:
        before, after = item["size"], item["outputSize"]
        if phase != "restore":
            work += before + (after if phase == "prepare" else 0)
        parent = _target(directory, item["path"]).parent
        device = parent.stat().st_dev
        growth, peak, _ = volumes.get(device, (0, 0, parent))
        if phase == "restore":
            before, after = after, before
        peak = max(peak, growth + after)
        growth += max(0, after - before)
        volumes[device] = (growth, peak, parent)
    game = [(parent, peak) for _, peak, parent in volumes.values()]
    return [(workdir, work), *game]


def selection_options(summary):
    # Journals from before the optional filters used 4096 px for both scales.
    options = dict(max_size=summary.get("maxSize", 4096), lod_filter=summary.get("lodFilter", False),
                   tiny_skip=summary.get("tinySkip", 0), use_materials=summary.get("materialSelection", False))
    if "categories" in summary:
        options["categories"] = archives.category_selection(summary["categories"])
    return options


def _seconds(scale, pixels, parallel_pixels):
    # i5-6600, Pillow 13, decode + upscale + mip encoding, seconds per output MP.
    # Three workers gave ~1.7x throughput. Large textures can run serially.
    fast, slow = (0.27, 0.41) if scale == 2 else (0.22, 0.34)
    low = fast * parallel_pixels / 1_000_000
    high = slow * pixels / 1_000_000
    return low, high


def _estimate(scale, pixels, parallel_pixels):
    if not pixels:
        return "", 0
    low, high = _seconds(scale, pixels, parallel_pixels)
    if high < 60:
        text = say("Estimated preparation time under 1 min", "Szacowany czas przygotowania poniżej 1 min")
    elif low >= 3600:
        first = int(low / 3600)
        last = math.ceil(high / 3600)
        text = say(f"Estimated preparation time {first}–{last} h",
                   f"Szacowany czas przygotowania {first}–{last} h")
    else:
        first = max(1, int(low / 60))
        last = max(first + 1, math.ceil(high / 60))
        text = say(f"Estimated preparation time {first}–{last} min",
                   f"Szacowany czas przygotowania {first}–{last} min")
    return text, (low + high) / 2


def _progress(update, started, count, total, name, stage, processed_pixels=0, total_pixels=0, estimate=0):
    done, work = (processed_pixels, total_pixels) if total_pixels else (count, total)
    percent = done * 100 // work
    remaining = ""
    if 0 < done < work:
        elapsed = time.monotonic() - started
        if total_pixels and estimate:
            # Give the initial estimate 30 seconds of weight so the first
            # archive hash and the first small texture cannot dominate ETA.
            elapsed += 30
            rate = (done + 30 * work / estimate) / elapsed
        else:
            rate = done / max(elapsed, 0.001)
        seconds = max(1, round((work - done) / rate))
        remaining = f" · ok. {seconds // 60} min {seconds % 60} s" if seconds >= 60 else f" · ok. {seconds} s"
    update((percent, f"{stage} {count}/{total} · {name}{remaining}"))


def _candidates(directory, issues, cancel):
    def failed(error):
        issues[f"Brak dostępu do {error.filename}"] += 1

    paths = []
    for current, dirs, names in os.walk(directory, onerror=failed):
        gta._check_cancel(cancel)
        for folder in dirs[:]:
            if folder.casefold() in MOD_DIRS or (Path(current) / folder).is_symlink():
                dirs.remove(folder)
                issues["pominięte katalogi modów, kopii lub dowiązania"] += 1
        for name in sorted(names):
            gta._check_cancel(cancel)
            if Path(name).suffix.lower() in {".img", ".wtd", ".wdr"}:
                paths.append((Path(current) / name).relative_to(directory).as_posix())
    return paths


def scan(root, workdir, scale, cancel, update, max_size=None, lod_filter=True, tiny_skip=64, categories=None):
    gta._check_cancel(cancel)
    categories = archives.category_selection(categories)
    max_size = archives.size_limit(scale, max_size)
    if scale not in (2, 4):
        raise RemasterError("Wybierz skalę 2× lub 4×.")
    directory, _ = gta._game_directory(root)
    with _locked(workdir):
        old = _load(workdir)
        if (old and old["phase"] != "ready") or gta.installed(root, workdir):
            raise RemasterError("Przed skanem cofnij poprzednią instalację.")
        _cleanup_orphan_stages(workdir, old["stage"] if old else "")
        skipped, issues = Counter(), Counter()
        files = []
        category_stats = {key: dict(textures=0, estimatedSeconds=0.0) for key in archives.CATEGORIES}
        eligible = 0
        total_pixels = 0
        parallel_pixels = 0
        started = time.monotonic()
        paths = _candidates(directory, issues, cancel)
        for i, name in enumerate(paths):
            gta._check_cancel(cancel)
            _progress(update, started, i, len(paths), name, "Skanowanie plików")
            try:
                path = _target(directory, name)
                before = path.stat()
                file_stats = {}
                changes, estimate, pixels = archives.inspect(
                    path, scale, skipped, issues, cancel, max_size=max_size, lod_filter=lod_filter,
                    tiny_skip=tiny_skip, relative_path=name, categories=categories, category_stats=file_stats)
                if not changes:
                    continue
                digest = _hash(path, cancel)
                after = path.stat()
                if (before.st_ino, before.st_ctime_ns) != (after.st_ino, after.st_ctime_ns):
                    raise RemasterError(f"Plik {name} zmienił się podczas skanowania.")
            except (OSError, RemasterError) as error:
                gta._check_cancel(cancel)
                issues[str(error)] += 1
                continue
            total_pixels += pixels
            speedup = math.sqrt(min(archives.WORKERS, len(changes)))
            parallel_pixels += pixels / speedup
            for key, stats in file_stats.items():
                category_stats[key]["textures"] += stats["textures"]
                cost = _seconds(scale, stats["pixels"], stats["pixels"] / speedup)
                category_stats[key]["estimatedSeconds"] += sum(cost) / 2
            eligible += sum(map(len, changes.values()))
            files.append(dict(path=name, size=before.st_size, outputSize=estimate, before=digest, changes=changes))
        total = eligible + sum(skipped.values())
        space = _space(files, workdir, directory, "prepare")
        reasons = [f"{key} ({value})" for key, value in skipped.most_common()]
        problems = [f"{key} ({value})" for key, value in issues.most_common()]
        text = "Pominięte tekstury — " + ", ".join(reasons) if reasons else ""
        if problems:
            text += ("\n" if text else "") + "Poza licznikiem — " + ", ".join(problems)

        time_estimate, seconds = _estimate(scale, total_pixels, parallel_pixels)
        for stats in category_stats.values():
            stats["timeShare"] = round(100 * stats["estimatedSeconds"] / seconds, 1) if seconds else 0
        warnings = []
        if eligible:
            warnings.append(say(
                "Preparing the full game can take hours. You can cancel safely. Game files change only when you choose Install.",
                "Przygotowanie całej gry może potrwać kilka godzin. Możesz je bezpiecznie anulować. "
                "Pliki gry zmienią się dopiero po wybraniu instalacji."))
        if scale == 4:
            warnings.append(say(
                "4× can exhaust GTA IV’s memory and make distant textures disappear. We recommend 2×.",
                "Przy 4× w GTA IV może zabraknąć pamięci i odległe tekstury mogą znikać. Zalecamy 2×."))
        summary = dict(scanScale=scale, materialSelection=True, eligible=eligible, total=total,
                       categories=categories, categoryStats=category_stats,
                       maxSize=max_size, lodFilter=lod_filter, tinySkip=tiny_skip, totalPixels=total_pixels,
                       summary=f"{eligible} z {total} tekstur można ulepszyć",
                       skipped=text,
                       space=(f"Skala {scale}× · pliki do zmiany: {len(files)}. "
                              f"Na wynik i kopie do {_describe(space[0][1])}, "
                              f"na dysku gry dodatkowo do {_describe(sum(size for _, size in space[1:]))}.") if files else "",
                       timeEstimate=time_estimate,
                       warnings="\n".join(warnings))
        gta._check_cancel(cancel)
        if old:
            _discard(workdir, old)
        return dict(files=files, summary=summary, directory=directory, estimatedSeconds=seconds)


def _discard(workdir, data):
    (workdir / JOURNAL).unlink()
    gta._sync_directory(workdir)
    shutil.rmtree(workdir / data["stage"], ignore_errors=True)


def prepare(root, workdir, plan, cancel, update):
    directory, _ = gta._game_directory(root)
    summary = plan["summary"]
    if directory != plan["directory"] or not summary["eligible"]:
        raise RemasterError("Zeskanuj instalację GTA IV ponownie.")
    max_size = archives.size_limit(summary["scanScale"], summary.get("maxSize"))
    total_pixels = summary.get("totalPixels", 0)

    with _locked(workdir):
        if _load(workdir) or gta.installed(root, workdir):
            raise RemasterError("Stan instalacji zmienił się. Odśwież widok gry.")
        _cleanup_orphan_stages(workdir)
        gta._free_space(_space(plan["files"], workdir, directory, "prepare"))
        stage = Path(tempfile.mkdtemp(dir=workdir, prefix="batch-"))
        started = time.monotonic()
        count = 0
        processed_pixels = 0
        counting = Lock()
        files = []

        def advance(pixels):
            nonlocal count, processed_pixels
            with counting:
                count += 1
                processed_pixels += pixels
                _progress(update, started, count, summary["eligible"], name, "Ulepszanie tekstur",
                          processed_pixels, total_pixels, plan.get("estimatedSeconds", 0))

        try:
            for i, item in enumerate(plan["files"]):
                name = item["path"]
                path = _target(directory, name)
                target = stage / f"{i}.new"
                if _hash(path, cancel) != item["before"]:
                    raise RemasterError(f"Plik {name} zmienił się od skanu. Zeskanuj grę ponownie.")
                try:
                    archives.rebuild(path, target, item["changes"], summary["scanScale"], cancel,
                                     advance, max_size)
                except (OSError, RemasterError) as error:
                    gta._check_cancel(cancel)
                    raise RemasterError(f"Nie udało się przygotować {name}.", str(error)) from error
                if _hash(path, cancel) != item["before"]:
                    raise RemasterError(f"Plik {name} zmienił się podczas pracy.")
                files.append(dict(path=name, before=item["before"], size=item["size"],
                                  after=_hash(target, cancel), outputSize=target.stat().st_size,
                                  backup=f"{i}.bak", output=f"{i}.new"))
            gta._check_cancel(cancel)
            if count != summary["eligible"] or (total_pixels and processed_pixels != total_pixels):
                raise RemasterError("Liczba zapisanych tekstur różni się od wyniku skanu.")
            gta._atomic_json(workdir / JOURNAL, dict(phase="ready", stage=stage.name, files=files,
                                                    directory=str(directory), summary=summary))
        finally:
            if not (workdir / JOURNAL).exists():
                shutil.rmtree(stage, ignore_errors=True)
        return state(workdir)


def _copy(source, target, digest, guard, name):
    try:
        gta._copy_verified(source, target, digest, guard=guard)
    except (OSError, RemasterError) as error:
        raise RemasterError(f"Nie udało się zapisać pliku {name}.", str(error)) from error


def _stage_file(stage, item, index, restore):
    field = "backup" if restore else "output"
    fallback = f"{index}.bak" if restore else f"{index}.new"
    return stage / item.get(field, fallback)


def _keep_restore_conflicts(workdir, data, conflicts, messages):
    data["files"] = conflicts
    data["phase"] = "restoring"
    gta._atomic_json(workdir / JOURNAL, data)
    details = "\n".join(messages)
    raise RemasterError(f"Cofanie niepełne. Zachowano pliki z konfliktami i ich dostępne kopie.\n{details}")


def _commit(directory, workdir, data, restore, update, rollback=False):
    stage = workdir / data["stage"]
    files = data["files"]
    for i, item in enumerate(files):
        item.setdefault("backup", f"{i}.bak")
        item.setdefault("output", f"{i}.new")
    started = time.monotonic()
    action = "Cofanie zmian" if restore else "Instalowanie"
    pending = []
    conflicts = []
    conflict_messages = []
    for i, item in enumerate(files):
        name = item["path"]
        _progress(update, started, i, len(files) * 2, name, "Sprawdzanie plików")
        try:
            path = _target(directory, name)
            current = sha256(path)
        except (OSError, RemasterError) as error:
            if not restore:
                raise
            conflicts.append(item)
            conflict_messages.append(f"{name} — {error}")
            continue
        if restore and current == item["before"]:
            continue
        guard, digest = (item["after"], item["before"]) if restore else (item["before"], item["after"])
        if current != guard:
            if not restore:
                raise RemasterError(f"Konflikt w pliku {name}. Zachowano późniejsze zmiany.")
            conflicts.append(item)
            conflict_messages.append(f"{name} — plik zmieniono po remasterze")
            continue
        source = _stage_file(stage, item, i, restore)
        if source.is_symlink() or not source.is_file() or sha256(source) != digest:
            if not restore:
                raise RemasterError(f"Brak poprawnej kopii dla {name}. Zachowano pliki gry.")
            conflicts.append(item)
            conflict_messages.append(f"{name} — brak poprawnej kopii GameOpti")
            continue
        pending.append((i, item, source, digest, guard))
    if restore and not pending and (conflicts or not rollback):
        if conflicts:
            _keep_restore_conflicts(workdir, data, conflicts, conflict_messages)
        _discard(workdir, data)
        return dict(status="idle", message="Cofnięto cały remaster GTA IV.", progress=0,
                    summary="", space="", skipped="", eligible=0, improved=0, total=0, scanScale=0)
    if pending:
        gta._free_space(_space([row[1] for row in pending], workdir, directory, "restore" if restore else "install"))
        if not restore:
            for i, item, *_ in pending:
                path = _target(directory, item["path"])
                _copy(path, _stage_file(stage, item, i, True), item["before"], None, item["path"])
        data["phase"] = "restoring" if restore else "installing"
        gta._atomic_json(workdir / JOURNAL, data)
    for n, (_, item, source, digest, guard) in enumerate(pending):
        name = item["path"]
        _progress(update, started, len(files) + n, len(files) + len(pending), name, action)
        _copy(source, _target(directory, name), digest, guard, name)
    if rollback:
        if conflicts:
            for i, item, *_ in pending:
                _stage_file(stage, item, i, True).unlink(missing_ok=True)
            _keep_restore_conflicts(workdir, data, conflicts, conflict_messages)
        data["phase"] = "ready"
        gta._atomic_json(workdir / JOURNAL, data)
        for i, item in enumerate(files):
            _stage_file(stage, item, i, True).unlink(missing_ok=True)
        return
    if restore:
        if conflicts:
            for i, item, *_ in pending:
                _stage_file(stage, item, i, True).unlink(missing_ok=True)
            _keep_restore_conflicts(workdir, data, conflicts, conflict_messages)
        _discard(workdir, data)
        return dict(status="idle", message="Cofnięto cały remaster GTA IV.", progress=0,
                    summary="", space="", skipped="", eligible=0, improved=0, total=0, scanScale=0)
    data["phase"] = "installed"
    gta._atomic_json(workdir / JOURNAL, data)
    for i, item, *_ in pending:
        _stage_file(stage, item, i, False).unlink(missing_ok=True)
    return state(workdir)


def apply(root, workdir, restore, update):
    directory, _ = gta._game_directory(root)
    with _locked(workdir):
        data = _load(workdir)
        if (not data or data["directory"] != str(directory) or (data["phase"] == "ready") == restore
                or gta.installed(root, workdir)):
            raise RemasterError("Stan instalacji GTA IV zmienił się. Odśwież widok gry.")
        try:
            return _commit(directory, workdir, data, restore, update)
        except Exception as error:
            if not restore and data["phase"] == "installing":
                try:
                    _commit(directory, workdir, data, True, update, rollback=True)
                except Exception as rollback:
                    raise RemasterError(f"{error} Cofanie wymaga uwagi. {rollback}") from error
                raise RemasterError(f"{error} Wycofano instalację.") from error
            raise
