import fcntl
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile, mkdtemp

from . import wolvenkit_setup
from .atomic_file import _atomic_write
from .texture_remaster import MODES, RemasterError, prepare, sha256


def _run(command, windows, arguments, cancel, message):
    args = [
        wolvenkit_setup.windows_path(value) if windows and isinstance(value, Path) else str(value)
        for value in arguments
    ]
    try:
        process = subprocess.Popen(command + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   encoding="utf-8", errors="replace", start_new_session=True)
    except OSError as error:
        raise RemasterError(message, str(error)) from error
    with process:
        while True:
            try:
                output = process.communicate(timeout=0.25)[0]
                break
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    wolvenkit_setup.stop(process)
                    raise RemasterError("cancelled") from None
        if cancel.is_set():
            raise RemasterError("cancelled")
    if "DirectXTexNet.TexHelper" in output and not windows:
        raise RemasterError("Eksport tekstury wymaga WolvenKit przez Wine. Użyj przycisku „Skonfiguruj eksport przez Wine”.", output)
    if process.returncode:
        raise RemasterError(message, output or f"Kod zakończenia: {process.returncode}")
    return output


def _sample(root, stage, command, windows, cancel):
    content = root / "archive" / "pc" / "content"
    archives = sorted(content.glob("basegame*.archive"))
    if not archives:
        raise RemasterError("Nie znaleziono archiwów gry w archive/pc/content.", str(content))
    raw = stage / "raw"
    cooked = stage / "cooked"
    raw.mkdir()
    cooked.mkdir()
    pattern = r"(?i)(vehicle|jacket).*_(d|diffuse|albedo|basecolor)\.xbm$"
    for archive in sorted(archives, key=lambda path: ("appearance" not in path.name, path.name)):
        listing = _run(command, windows, ["archive", archive, "-l", "-r", pattern],
                       cancel, "WolvenKit nie odczytał listy zasobów Cyberpunka.")
        candidates = sorted(line.strip() for line in listing.splitlines() if re.search(pattern, line.strip()))
        if not candidates:
            continue
        selected = candidates[0]
        output = _run(command, windows, [
            "uncook", archive, "-gp", root, "-o", cooked, "--raw", raw,
            "-r", "^" + re.escape(selected) + "$", "--uext", "png", "-u",
        ], cancel, "WolvenKit nie odczytał tekstury z archiwum Cyberpunka.")
        for candidate in sorted(raw.rglob("*.png")):
            relative = candidate.relative_to(raw)
            xbm = cooked / relative.with_suffix(".xbm")
            if xbm.is_file():
                return candidate, relative, xbm
        raise RemasterError("WolvenKit nie zapisał próbki PNG i odpowiadającego jej pliku XBM.", output)
    raise RemasterError("Nie znaleziono obsługiwanej próbki koloru w archiwach Cyberpunka.")



def prepare_sample(root, workdir, mode, scale, max_size, cancel, progress, *, legacy_lanczos=False):
    if mode not in MODES or scale not in (2, 4) or not 1 <= max_size <= 4096:
        raise RemasterError("Wybierz prawidłowy tryb, skalę i limit do 4096 px.")
    if mode != MODES[0]:
        raise RemasterError(f"Brak skonfigurowanego modelu dla trybu {mode}. Wybierz Remaster Tekstur.")
    progress("export", 10, "Sprawdzanie WolvenKit i archiwów Cyberpunka…")
    command, _version, windows = wolvenkit_setup.find_texture_wolvenkit(root, cancel)
    workdir.mkdir(parents=True, exist_ok=True)
    stage = Path(mkdtemp(prefix="sample-", dir=workdir))
    try:
        source, relative, xbm = _sample(root, stage, command, windows, cancel)
        progress("process", 45, "Skalowanie tekstury koloru…")
        manifest = prepare(source, stage, mode, scale, max_size, limit=1, cancel_event=cancel,
                           legacy_lanczos=legacy_lanczos)
        modded = stage / "mod"
        resource = modded / relative.with_suffix(".xbm")
        resource.parent.mkdir(parents=True)
        shutil.copy2(xbm, resource)
        progress("import", 70, "Kodowanie pliku XBM…")
        record = manifest["records"][0]
        _run(command, windows, ["import", Path(record["output"]), "-o", resource.parent, "-k"],
             cancel, "Nie udało się ponownie zakodować tekstury XBM.")
        if sha256(resource) == sha256(xbm):
            raise RemasterError("WolvenKit nie zapisał zmienionej tekstury w pliku XBM.")
        packed = stage / "packed"
        packed.mkdir()
        progress("pack", 85, "Pakowanie osobnego moda Cyberpunka…")
        output = _run(command, windows, ["pack", modded, "-o", packed],
                      cancel, "Nie udało się spakować moda Cyberpunka.")
        archive = packed / "mod.archive"
        if not archive.is_file() or archive.stat().st_size == 0:
            raise RemasterError("WolvenKit nie utworzył archiwum moda.", output)
        manifest["archive"] = str(archive)
        with (workdir / "install.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if installed(root, workdir):
                raise RemasterError("Cofnij zainstalowaną próbkę przed przygotowaniem kolejnej.")
            journal = {"source": str(archive), "sha256": sha256(archive)}
            _save(workdir, journal)
        return {"manifest": manifest, "sampleName": source.stem,
                "searchHint": f"Tekstura koloru z zasobu {relative.with_suffix('.xbm').as_posix()}."}
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _target(root):
    directory = root / "archive" / "pc" / "mod"
    if not directory.resolve().is_relative_to(root):
        raise RemasterError("Katalog modów prowadzi poza folder gry.")
    return directory / "GameOpti-TEST-Remaster.archive"


def _journal(workdir):
    path = workdir / "cyberpunk.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def _save(workdir, data):
    _atomic_write(workdir / "cyberpunk.json", json.dumps(data))


def installed(root, workdir):
    target = _target(root)
    journal = _journal(workdir)
    return bool(journal and not target.is_symlink() and target.is_file() and sha256(target) == journal["sha256"])


def install(root, workdir):
    with (workdir / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        journal = _journal(workdir)
        if not journal:
            raise RemasterError("Najpierw przygotuj próbkę Cyberpunka.")
        target = _target(root)
        target.parent.mkdir(exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                with open(journal["source"], "rb") as source:
                    shutil.copyfileobj(source, handle)
                handle.flush()
                os.fsync(handle.fileno())
                if sha256(temporary) != journal["sha256"]:
                    raise RemasterError("Suma kontrolna próbki Cyberpunka nie zgadza się.")
                target.hardlink_to(temporary)
            except FileExistsError as error:
                raise RemasterError(f"W katalogu gry jest już plik {target.name}. Zachowano go.", str(error)) from error
            finally:
                temporary.unlink(missing_ok=True)


def restore(root, workdir):
    with (workdir / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not installed(root, workdir):
            raise RemasterError("Archiwum próbki zostało usunięte lub zmienione. Zachowano bieżącą zawartość katalogu modów.")
        _target(root).unlink()
