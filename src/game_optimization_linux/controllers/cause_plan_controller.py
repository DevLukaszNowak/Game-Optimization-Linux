"""Apply, verify and revert the launch part of a cause plan.

The launch changes reuse the measured-optimization writers and restore points.
They are verified by the same single VerseHUD comparison as a settings bundle,
but keep their own change record so each part can be reverted on its own.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import logging
from typing import Any, Mapping
from uuid import uuid4

from ..models import OptimizationAnalysis
from ..services import measured_optimization as mo
from ..services.cause_plans import FPS_CAP, build_cause_plans, selected_items
from ..services.gpu_memory import load_profile
from ..services.performance_session import ACTIVE_SESSION_STATUSES

logger = logging.getLogger(__name__)


class CausePlanController:
    def __init__(self, app: Any) -> None:
        self._app = app

    @property
    def _measured(self) -> Any:
        return self._app._measured_optimization

    def _context(self, game_id: str) -> tuple[Any, str, Any, Any, list[dict[str, Any]]]:
        game, key = self._measured._game(game_id)
        analysis = self._app._optimization_analyses.get(game_id)
        if game is None or not key or not isinstance(analysis, OptimizationAnalysis):
            return game, key, analysis, None, []
        app_id = self._app._optimization_controller._profile_key(game)
        sessions = self._app._baseline_sessions
        baseline = sessions.load_measurement(app_id, slot="before")
        session = sessions.load(app_id)
        fp = self._measured.fingerprint(game, key)
        protection = (self._measured._gpu_protection(key, session)
                      if session is not None and session.kind == "baseline" else "unknown")
        ctx = self._measured.candidate_context(game, key, {
            "goal": {"id": "maximum_performance", "qualityConsent": True},
            "baseline": {"gpuProtection": protection}}, fp)
        memory = getattr(getattr(self._app, "_gpu_memory_controller", None), "cache", {}).get(game.id, {})
        # The card's cache only says what the host can do; the profile is read from disk.
        try:
            profile = load_profile(self._measured._gpu_key(key), self._measured._games_root)
            readable = True
        except (OSError, ValueError):
            profile, readable = {}, False
        smart = {"available": readable and bool((memory.get("system") or {}).get("resourceControlAvailable")),
                 "enabled": bool(profile.get("smartScope")), "mode": str(profile.get("smartMode") or "monitor")}
        upscaler = str(fp.active.get("upscaler") or "None")
        plans = build_cause_plans(ctx, baseline, analysis.bottleneck, smart=smart, upscaler=upscaler,
                                  upscaling=upscaler not in ("None", "Unknown") or ctx.upscaling_supported)
        return game, key, analysis, (ctx, baseline), plans

    def plan(self, game_id: str) -> dict[str, Any]:
        try:
            game, key, analysis, context, plans = self._context(game_id)
        except Exception as error:  # noqa: BLE001 - shown, never fatal
            logger.warning("Cause plan failed for %s: %s", game_id, error)
            return {"plans": [], "error": str(error) or type(error).__name__}
        if context is None:
            return {"plans": []}
        ctx, baseline = context
        service = self._app._optimization_change_service
        active = self._app._optimization_controller._active_optimization_change(game) or {}
        launch = service.latest_bundle(game, "launch_bundle")
        reason = ""
        if active:
            reason = "Finish the current comparison cycle before applying another change"
        elif analysis.baseline_stale or baseline is None or not baseline.available or baseline.recorder != "VerseHUD":
            reason = "Record a VerseHUD baseline to apply and verify launch changes"
        elif self._measured._kind(game)[1]:
            reason = mo.support(*self._measured._kind(game))["reason"]
        elif ctx.frame_generation_active:
            reason = "Frame generation is active, so rendered FPS is not measured"
        has_auto = any(item["kind"] == "auto" for plan in plans for item in plan["items"])
        token = hashlib.sha256(json.dumps(
            [game_id, baseline.to_dict() if baseline else None, plans], sort_keys=True,
            default=str).encode()).hexdigest()
        return {"plans": plans, "token": token, "blockedReason": reason,
                "canApply": bool(has_auto and not reason),
                "pending": bool(launch.get("state") == "applied"), "bundle": launch}

    def apply(self, game_id: str, item_ids: list[str], token: str,
              settings: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Apply the selected launch items, optionally with the settings plan."""

        game = self._app._resolve_game(game_id, show_error=False)
        if game is None:
            return {"success": False, "error": "Game is unavailable"}
        try:
            view = self.plan(game_id)
            if not view.get("canApply") or token != view.get("token"):
                raise RuntimeError(view.get("blockedReason") or "The plan changed. Review it before applying.")
            items = selected_items(view["plans"], [str(item) for item in item_ids])
            if not items:
                raise ValueError("Select at least one launch change")
            if settings and any(item["id"] == FPS_CAP for item in items):
                raise ValueError("Measure the FPS limit on its own; it would hide the gain from graphics settings")
            game, key = self._measured._game(game_id)
            busy = self._measured.busy_reason(game, key)
            if busy:
                raise RuntimeError(busy)
        except Exception as error:  # noqa: BLE001
            return {"success": False, "error": str(error) or type(error).__name__}
        applied_settings: dict[str, Any] = {}
        if settings:
            result = self._app._optimization_controller.applySettingsPlan(
                game_id, str(settings.get("goal") or ""), int(settings.get("target") or 0),
                bool(settings.get("preferences")), str(settings.get("token") or ""), compare=True)
            if not result.get("success"):
                return result
            applied_settings = result["change"]
        try:
            manifest = self._apply_launch(game, key, items)
        except Exception as error:  # noqa: BLE001 - undo both parts, then report
            logger.warning("Launch changes failed for %s: %s", game.id, error)
            message = str(error) or type(error).__name__
            if applied_settings:
                undone = self._app._optimization_controller.revertOptimizationChange(game_id, applied_settings["id"])
                if not undone.get("success"):
                    message += "; " + str(undone.get("error"))
            return {"success": False, "error": message}
        sessions = self._app._baseline_sessions
        sessions.clear_measurement(self._app._optimization_controller._profile_key(game), slot="after")
        self._app._optimization_applied_changes.pop(game.id, None)
        self._app._optimization_comparisons.pop(game.id, None)
        self._app.optimizationAnalysisChanged.emit(game.id)
        return {"success": True, "change": manifest}

    def _apply_launch(self, game: Any, key: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        measured = self._measured
        changes = [change for item in items for change in item["changes"]]
        restore_id = uuid4().hex
        entries = measured.store.create_restore_point(key, restore_id, measured._paths(key, changes))
        try:
            measured._write_changes(game, key, changes)
            measured._sync_launcher(game)
            return self._app._optimization_change_service.record_launch_change(
                game, key=key, restore_id=restore_id, files=measured.store.seal(entries),
                items=[{name: item[name] for name in ("id", "layer", "title", "changes", "value") if name in item}
                       for item in items])
        except BaseException:
            measured.store.restore(key, restore_id, entries, force=True)
            measured._sync_launcher(game)
            raise

    def verify(self, game: Any, app_id: str, session: Any) -> None:
        """Store whether the comparison launch really used the launch changes."""

        service = self._app._optimization_change_service
        manifest = service.latest_bundle(game, "launch_bundle")
        if manifest.get("state") != "applied":
            return
        directory = getattr(session, "directory", None)
        if directory is not None and (directory / "import-source.json").is_file():
            service.update_launch_change(
                game, manifest["id"], activation={"verified": False, "imported": True, "failed": []})
            return
        try:
            key = str(manifest["key"])
            try:
                report = json.loads(self._app._runner_report_path(app_id).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                report = {}
            summary = None
            if report.get("gpuMemoryMetrics") and report.get("baselineSessionId") == session.id:
                from pathlib import Path
                try:
                    summary = json.loads(Path(report["gpuMemoryMetrics"]).with_name(
                        "gpu-memory-summary.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    summary = None
            kind = self._measured._kind(game)[0]
            status = (dict(self._app._launcher_integration.status(game))
                      if kind in mo.candidates.HEROIC_LAUNCHERS else {})
            failed = []
            for item in manifest["items"]:
                if item["id"] == "smart_scope":
                    ok = self._smart_scope_ran(key, session)
                else:
                    ok = mo.verify_activation(item, launcher=kind, report=report, session_id=session.id,
                                              gpu_summary=summary, launcher_status=status)["verified"]
                if not ok:
                    failed.append(item["id"])
        except Exception as error:  # noqa: BLE001 - unverified, never assumed active
            logger.warning("Could not verify launch changes for %s: %s", game.id, error)
            failed = [item["id"] for item in manifest.get("items") or ()]
        service.update_launch_change(game, manifest["id"], activation={"verified": not failed, "failed": failed})

    def _smart_scope_ran(self, key: str, session: Any) -> bool:
        """The adaptive controller must have run in an active mode during this session."""
        path = self._measured._games_root / self._measured._gpu_key(key) / "gpu-memory-session.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            status = json.loads(path.with_name("smart-resource-status.json").read_text(encoding="utf-8"))
            started = datetime.fromisoformat(str(record["createdAt"]))
            observed = float(status["observedAt"])
            return (bool(record.get("smartScope")) and started >= session.created_at
                    and observed >= started.timestamp()
                    and status.get("mode") in ("balanced", "performance") and not status.get("errors"))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return False

    def check_revert(self, game: Any, manifest: Mapping[str, Any]) -> None:
        """Raise if ``revert`` would refuse; writes nothing."""
        busy = self._measured.busy_reason(game, str(manifest["key"]), allow_recording=True)
        if busy:
            raise RuntimeError(busy)
        self._measured.store.check_restore(
            str(manifest["key"]), str(manifest["restore_id"]), list(manifest["files"]))

    def revert(self, game: Any, change_id: str, comparison: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Restore the launch files; refuses if they changed in the meantime."""

        service = self._app._optimization_change_service
        manifest = service.launch_change(game, change_id)
        measured = self._measured
        app_id = self._app._optimization_controller._profile_key(game)
        session = self._app._baseline_sessions.load(app_id)
        busy = measured.busy_reason(game, str(manifest["key"]), allow_recording=True)
        if busy:
            raise RuntimeError(busy)
        if comparison is None and session is not None and session.status in ACTIVE_SESSION_STATUSES:
            raise RuntimeError("Wait for the current measurement to finish")
        measured.store.restore(str(manifest["key"]), str(manifest["restore_id"]), list(manifest["files"]))
        measured._sync_launcher(game)
        return service.finish_launch_change(game, change_id, "reverted", comparison=comparison)
