from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import logging
from pathlib import Path
from queue import Empty, SimpleQueue
import re
from threading import Event

from PIL import Image
from PySide6.QtCore import QTimer

from ..config import STATE_DIR
from ..services import cyberpunk_remaster, gta_iv_archives, gta_iv_batch, gta_iv_diagnostics
from ..services import gta_iv_remaster, gta_iv_report, quake_remaster, wolvenkit_setup
from ..services.texture_remaster import RemasterError
from ..services.remaster_text import localize, say, translate

log = logging.getLogger(__name__)


class GraphicsRemasterController:
    def __init__(self, app):
        self._app = app
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gameopti-remaster")
        self._jobs = {}
        self._states = {}
        self._plans = {}
        self._timer = QTimer(app)
        self._timer.setInterval(125)
        self._timer.timeout.connect(self._poll)

    def _game(self, game_id):
        if not game_id:
            return "", None, None
        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return "", None, None
        name = " ".join(re.findall(r"[a-z0-9]+", game.name.casefold()))
        app_id = str(game.steam_app_id or "")
        if app_id == "1091500" or name in {"cyberpunk 2077", "cyberpunk 2077 ultimate edition"}:
            adapter = "cyberpunk"
        elif app_id == "12210" or name in {
            "gta iv", "gta iv complete edition", "grand theft auto iv",
            "grand theft auto iv the complete edition", "grand theft auto iv complete edition",
        }:
            adapter = "gta-iv"
        elif name == "librequake":
            adapter = "librequake"
        elif app_id == "2310" or name == "quake":
            adapter = "quake"
        else:
            return "", None, None
        root = Path(game.install_path).resolve()
        if adapter == "gta-iv":
            try:
                root, _ = gta_iv_remaster._game_directory(root)
            except (OSError, RemasterError):
                pass
        installation = sha256(str(root).encode()).hexdigest()[:24]
        workdir = STATE_DIR / "remaster" / adapter / installation
        if adapter == "gta-iv" and root.name.casefold() == "gtaiv":
            # Steam used the parent path as the installation key in older builds.
            legacy = workdir.parent / sha256(str(root.parent).encode()).hexdigest()[:24]
            for journal in (gta_iv_batch.JOURNAL, "gta-iv.json"):
                if (workdir / journal).is_file():
                    break
                if (legacy / journal).is_file():
                    workdir = legacy
                    break
        return adapter, root, workdir

    def state(self, game_id):
        adapter, root, _ = self._game(game_id)
        state = {"adapter": adapter, "status": "idle", "progress": 0}
        if not adapter:
            state["message"] = say("Texture remastering is not supported for this game yet.", "Remaster tekstur tej gry nie jest jeszcze obsługiwany")
        elif adapter == "gta-iv":
            state.update(sample="moon", message=say("Scan the game or prepare a sample to preview it.", "Zeskanuj grę lub przygotuj próbkę do podglądu."))
        elif adapter in quake_remaster.SAMPLES:
            state["message"] = say("A texture sample from a classic BSP map.", "Próbka tekstury z klasycznej mapy BSP.")
        else:
            state["message"] = say("The sample will be saved as a separate Cyberpunk 2077 mod.", "Próbka zostanie zapisana jako osobny mod Cyberpunka 2077.")
        if adapter:
            state.update(self._states.get((game_id, root), {}))
        return localize(state)

    def _update(self, game_id, root, **values):
        self._states.setdefault((game_id, root), {}).update(values)
        self._app.graphicsRemasterChanged.emit(game_id)

    def _submit(self, game_id, action, callback, status, message, cancellable=False):
        adapter, root, workdir = self._game(game_id)
        if not adapter or game_id in self._jobs:
            return {"success": False}
        cancel = Event()
        updates = SimpleQueue()

        def run():
            return callback(adapter, root, workdir, cancel, updates.put)

        future = self._executor.submit(run)
        previous = "idle" if action == "prepare" else self.state(game_id)["status"]
        self._jobs[game_id] = (future, cancel, updates, action, root, previous)
        values = {"status": status, "progress": 0, "message": message, "detail": "",
                  "failed": False, "cancellable": cancellable}
        if action in {"report", "applyBatch"}:
            values.update(report={})
        if action in {"diagnose", "applyBatch", "scan"}:
            values.update(diagnostics={})
        if action == "prepare":
            values.update(previewBefore="", previewAfter="", previewBeforeWidth=0, previewBeforeHeight=0,
                          previewAfterWidth=0, previewAfterHeight=0, comparisonRegion={},
                          sampleName="", searchHint="")
        self._update(game_id, root, **values)
        self._timer.start()
        return {"success": True}

    def inspect(self, game_id):
        state = self.state(game_id)
        if not state["adapter"] or state.get("checked"):
            return

        def check(adapter, root, workdir, cancel, _update):
            if adapter == "gta-iv":
                batch = gta_iv_batch.state(workdir)
                if batch:
                    return {"edition": gta_iv_remaster.detect(root), "installed": False, "batch": batch}
                installed = gta_iv_remaster.installed_sample(root, workdir)
                return {"edition": gta_iv_remaster.detect(root), "installed": bool(installed),
                        "sample": installed or "moon"}
            if adapter in quake_remaster.SAMPLES:
                return quake_remaster.inspect(root, workdir, adapter)
            result = {"installed": cyberpunk_remaster.installed(root, workdir)}
            try:
                _command, version = wolvenkit_setup.find_wolvenkit(cancel)
                result["version"] = version
            except wolvenkit_setup.WolvenKitError as error:
                result.update(message=str(error), detail=error.detail)
            return result

        self._submit(game_id, "inspect", check, "checking", say("Checking the installation…", "Sprawdzanie instalacji…"))

    def configure(self, game_id, windows=False):
        if self.state(game_id)["adapter"] != "cyberpunk":
            return {"success": False}

        def setup(_adapter, root, _workdir, cancel, update):
            progress = lambda message, percent: update((percent, message))
            if windows:
                _command, version = wolvenkit_setup.configure_windows_wolvenkit(cancel, progress, root)
            else:
                _command, version = wolvenkit_setup.configure_wolvenkit(cancel, progress)
            return {"version": version, "windows": windows}

        return self._submit(game_id, "configure", setup, "running", say("Setting up WolvenKit…", "Konfigurowanie WolvenKit…"), True)

    def select_sample(self, game_id, sample):
        state = self.state(game_id)
        if (state["adapter"] != "gta-iv" or sample not in gta_iv_remaster.SAMPLE_HINTS
                or state["status"] not in {"idle", "ready"} or game_id in self._jobs or not state.get("checked")):
            return
        if state["sample"] == sample:
            return
        _, root, _ = self._game(game_id)
        message = gta_iv_remaster.SAMPLE_HINTS[sample]
        self._update(game_id, root, sample=sample, status="idle", message=message, failed=False,
                     previewBefore="", previewAfter="", detail="", installIssue="", progress=0)

    def start_sample(self, game_id, mode, scale, max_size, legacy_lanczos=False, test_marker=False):
        state = self.state(game_id)
        if not state.get("checked") or state["status"] not in {"idle", "ready"} or state.get("blocked"):
            return {"success": False}

        def prepare(adapter, root, workdir, cancel, update):
            progress = lambda _stage, percent, message: update((percent, message))
            if adapter == "gta-iv":
                result = gta_iv_remaster.prepare_sample(root, workdir, mode, scale, max_size, cancel,
                                                        progress, state["sample"], legacy_lanczos=legacy_lanczos,
                                                        test_marker=test_marker)
            elif adapter in quake_remaster.SAMPLES:
                result = quake_remaster.prepare_sample(root, workdir, adapter, mode, scale, max_size, cancel,
                                                        progress, legacy_lanczos=legacy_lanczos,
                                                        test_marker=test_marker)
            else:
                result = cyberpunk_remaster.prepare_sample(root, workdir, mode, scale, max_size, cancel,
                                                           progress, legacy_lanczos=legacy_lanczos)
            record = result["manifest"]["records"][0]
            with Image.open(record["source"]) as before, Image.open(record["output"]) as after:
                result["preview"] = {
                    "legacyLanczos": legacy_lanczos,
                    "testMarker": result["manifest"].get("testMarker", False),
                    "previewBefore": Path(record["source"]).as_uri(),
                    "previewAfter": Path(record["output"]).as_uri(),
                    "previewBeforeWidth": before.width,
                    "previewBeforeHeight": before.height,
                    "previewAfterWidth": after.width,
                    "previewAfterHeight": after.height,
                    "comparisonRegion": result["manifest"].get("comparisonRegion", {}),
                }
            return result

        return self._submit(game_id, "prepare", prepare, "running", say("Preparing the sample…", "Przygotowywanie próbki…"), True)

    def scan(self, game_id, scale, max_size=None, lod_filter=True, tiny_skip=64, categories=None):
        state = self.state(game_id)
        if (state["adapter"] != "gta-iv" or not state.get("checked") or state.get("blocked")
                or state["status"] not in {"idle", "ready", "scanned", "batchReady"}):
            return {"success": False}

        def scan_game(_adapter, root, workdir, cancel, update):
            return gta_iv_batch.scan(root, workdir, scale, cancel, update,
                                     max_size=max_size, lod_filter=lod_filter, tiny_skip=tiny_skip, categories=categories)

        return self._submit(game_id, "scan", scan_game, "running", say("Looking for GTA IV archives…", "Szukanie archiwów GTA IV…"), True)

    def start_batch(self, game_id, mode, scale, max_size=None, lod_filter=True, tiny_skip=64, categories=None):
        adapter, root, _ = self._game(game_id)
        plan = self._plans.get((game_id, root))
        if max_size is None:
            max_size = gta_iv_archives.size_limit(scale)
        try:
            categories = gta_iv_archives.category_selection(categories)
        except RemasterError:
            return {"success": False}
        if (adapter != "gta-iv" or self.state(game_id)["status"] != "scanned" or not plan
                or scale != plan["summary"]["scanScale"] or not plan["summary"]["eligible"]
                or categories != plan["summary"].get("categories")
                or max_size != plan["summary"]["maxSize"]
                or lod_filter != plan["summary"]["lodFilter"] or tiny_skip != plan["summary"]["tinySkip"]
                or mode != "Remaster Tekstur"):
            return {"success": False}

        def prepare(_adapter, root, workdir, cancel, update):
            return gta_iv_batch.prepare(root, workdir, plan, cancel, update)

        return self._submit(game_id, "batch", prepare, "running", say("Checking disk space…", "Sprawdzanie miejsca na dysku…"), True)

    def diagnose(self, game_id, scale, max_size=None, lod_filter=True, categories=None):
        state = self.state(game_id)
        if state["adapter"] != "gta-iv" or not state.get("checked") or scale not in (2, 4):
            return {"success": False}
        tiny_skip = 64
        if state["status"] == "scanned":
            scale, max_size = state["scanScale"], state["maxSize"]
            lod_filter, tiny_skip = state["lodFilter"], state["tinySkip"]
            categories = state.get("categories")

        def diagnose_game(_adapter, root, workdir, cancel, update):
            result = gta_iv_diagnostics.read(root, workdir, scale, cancel, update, max_size=max_size,
                                             lod_filter=lod_filter, tiny_skip=tiny_skip, categories=categories)
            return {"status": state["status"], "diagnostics": result}

        return self._submit(game_id, "diagnose", diagnose_game, "running", say("Reading IMG indexes…", "Odczytywanie indeksów IMG…"), True)

    def report(self, game_id):
        state = self.state(game_id)
        if state["adapter"] != "gta-iv" or state["status"] != "batchInstalled":
            return {"success": False}

        def read_report(_adapter, root, workdir, cancel, update):
            return gta_iv_report.read(root, workdir, cancel, update)

        return self._submit(game_id, "report", read_report, "running", say("Comparing files with backups…", "Porównywanie plików z kopiami…"), True)

    def apply_batch(self, game_id, restore):
        state = self.state(game_id)
        expected = "batchInstalled" if restore else "batchReady"
        if state["adapter"] != "gta-iv" or state["status"] != expected:
            return {"success": False}

        def apply(_adapter, root, workdir, _cancel, update):
            return gta_iv_batch.apply(root, workdir, restore, update)

        return self._submit(game_id, "applyBatch", apply, "running", say("Verifying GTA IV files…", "Weryfikowanie plików GTA IV…"))

    def cancel(self, game_id):
        job = self._jobs.get(game_id)
        if not job or job[0].done() or not self.state(game_id).get("cancellable"):
            return False
        job[1].set()
        self._update(game_id, job[4], cancellable=False, message=say("Cancelling…", "Anulowanie…"))
        return True

    def _apply(self, game_id, restore):
        expected = "installed" if restore else "ready"
        state = self.state(game_id)
        if not restore and state["adapter"] == "gta-iv" and state["sample"] != "moon":
            return {"success": False}
        if state["status"] != expected or (not restore and state.get("installIssue")):
            return {"success": False}

        def apply(adapter, root, workdir, _cancel, _update):
            if adapter == "gta-iv":
                game = self._app._resolve_game(game_id, show_error=False)
                if game is None or game.update_in_progress or self._app._recompression_game_running(game):
                    raise RemasterError(say("Close GTA IV and wait for the game update to finish.", "Zamknij GTA IV i poczekaj na zakończenie aktualizacji gry."))
                operation = gta_iv_remaster.restore if restore else gta_iv_remaster.install
                return operation(root, workdir, state["sample"])
            if adapter in quake_remaster.SAMPLES:
                return quake_remaster.apply(root, workdir, adapter, restore)
            operation = cyberpunk_remaster.restore if restore else cyberpunk_remaster.install
            return operation(root, workdir)

        if restore:
            return self._submit(game_id, "restore", apply, "running", say("Restoring the original…", "Przywracanie oryginału…"))
        return self._submit(game_id, "install", apply, "running", say("Installing the sample…", "Instalowanie próbki…"))

    def install(self, game_id):
        return self._apply(game_id, False)

    def restore(self, game_id):
        return self._apply(game_id, True)

    def _finish(self, game_id, root, action, result):
        result = localize(result)
        values = {"status": "idle", "cancellable": False, "detail": ""}
        if action == "inspect":
            version = result.get("version", "")
            values.update(checked=True, blocked=False, version=version, edition=result.get("edition", ""),
                          windows=bool(version and wolvenkit_setup.windows_configured(root)))
            values["message"] = result.get("message") or result.get("edition") or say(f"WolvenKit CLI {version} is ready.", f"WolvenKit CLI {version} jest gotowy.")
            values["detail"] = result.get("detail", "")
            if "searchHint" in result:
                values["searchHint"] = result["searchHint"]
            if "sample" in result:
                hint = translate(gta_iv_remaster.SAMPLE_HINTS[result["sample"]])
                values.update(sample=result["sample"], searchHint=hint,
                              message=say("Scan the game or prepare a sample to preview it.", "Zeskanuj grę lub przygotuj próbkę do podglądu."))
            if "batch" in result:
                values.update(result["batch"])
            if result["installed"]:
                values.update(status="installed", message=say("The sample is installed. You can undo it.", "Próbka jest zainstalowana. Możesz ją cofnąć."))
        elif action == "diagnose":
            values.update(result, progress=100, message=say("IMG diagnostics finished without changing game files.", "Zakończono diagnostykę IMG bez zmiany plików gry."))
        elif action == "report":
            values.update(report=result, status="batchInstalled", progress=100, message=result["headline"])
        elif action == "scan":
            self._plans[game_id, root] = result
            values.update(result["summary"], status="scanned", progress=100,
                          message=say("The scan finished. Game files were not changed.", "Skan zakończony. Pliki gry pozostały bez zmian."), previewBefore="",
                          previewAfter="", sampleName="", searchHint="", installIssue="")
        elif action in {"batch", "applyBatch"}:
            self._plans.pop((game_id, root), None)
            values.update(result)
        elif action == "configure":
            values.update(checked=True, version=result["version"], windows=result["windows"],
                          message=say(f"WolvenKit CLI {result['version']} is ready.", f"WolvenKit CLI {result['version']} jest gotowy."))
        elif action == "prepare":
            values.update(status="ready", progress=100, sampleName=result.get("sampleName", ""),
                          searchHint=result.get("searchHint", ""), message=say("The sample is ready to preview.", "Próbka jest gotowa do podglądu."))
            values.update(result["preview"], installIssue=result.get("installIssue", ""))
        elif action == "install":
            values.update(status="installed", progress=100, message=say("The sample is installed.", "Próbka jest zainstalowana."))
        else:
            values.update(message=say("The original texture was restored.", "Oryginalna tekstura została przywrócona."))
        self._update(game_id, root, **values)

    def _poll(self):
        for game_id, (future, cancel, updates, action, root, previous_status) in list(self._jobs.items()):
            latest = None
            try:
                while True:
                    latest = updates.get_nowait()
            except Empty:
                if latest is not None and not cancel.is_set():
                    self._update(game_id, root, progress=latest[0], message=translate(latest[1]))
            if not future.done():
                continue
            del self._jobs[game_id]
            try:
                self._finish(game_id, root, action, future.result())
                continue
            except (RemasterError, OSError) as error:
                cancelled = str(error) == "cancelled"
                values = {"status": previous_status, "cancellable": False,
                          "message": say("The operation was cancelled.", "Operacja została anulowana.") if cancelled else translate(str(error)),
                          "detail": translate(getattr(error, "detail", "")), "failed": not cancelled}
                if cancelled:
                    values["progress"] = 100 if previous_status in {"ready", "scanned", "batchReady", "batchInstalled"} else 0
                if action == "inspect":
                    values.update(blocked=True, checked=True)
            except Exception as error:
                log.exception("Texture remaster failed")
                values = {"status": previous_status, "cancellable": False, "failed": True,
                          "blocked": action == "inspect", "checked": True,
                          "message": say("The remaster operation failed.", "Operacja remasteringu nie powiodła się."), "detail": translate(str(error))}
            if action == "applyBatch":
                _, current, workdir = self._game(game_id)
                if current == root:
                    try:
                        current_state = gta_iv_batch.state(workdir)
                        current_state.pop("message", None)
                        values.update(current_state or {"status": "idle", "summary": "", "eligible": 0, "improved": 0})
                    except (OSError, ValueError, RemasterError):
                        values.update(status="idle", blocked=True)
            self._update(game_id, root, **values)
        if not self._jobs:
            self._timer.stop()

    def shutdown(self):
        for _future, cancel, _updates, _action, _root, _status in self._jobs.values():
            cancel.set()
        self._executor.shutdown(wait=False, cancel_futures=True)
