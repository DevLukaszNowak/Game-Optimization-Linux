from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from collections.abc import Callable
from typing import Any, Mapping
from uuid import uuid4

from game_optimization_linux.models import (
    BottleneckAnalysis,
    Game,
    GameFingerprint,
    GameOptimizationProfile,
    OptimizationCandidate,
    PerformanceMeasurement,
)
from .game_settings import (
    is_allowed_config_path,
    read_config_setting,
    replace_existing_setting,
    replace_setting_for_adapter,
)
from .settings_formats import read_setting_for_adapter, replace_dl2_setting, replace_json_option


_UNREAL_POOL = re.compile(
    r"(?im)^(?P<prefix>\s*r\.Streaming\.PoolSize\s*=\s*)(?P<value>[0-9]+)(?P<suffix>\s*(?:[;#].*)?)$"
)


class GameRecommendationEngine:
    def recommend(
        self,
        fingerprint: GameFingerprint,
        measurement: PerformanceMeasurement | None,
        bottleneck: BottleneckAnalysis,
        profile: GameOptimizationProfile,
        *,
        gamemode_available: bool,
        gamescope_available: bool,
    ) -> tuple[OptimizationCandidate, ...]:
        results: list[OptimizationCandidate] = []
        if (
            fingerprint.engine.value == "Unreal Engine"
            and fingerprint.engine.confidence >= 0.75
            and bottleneck.conclusion == "vram_pressure"
            and bottleneck.confidence >= 0.60
            and measurement is not None
            and measurement.available
            and measurement.quality in {"medium", "high"}
        ):
            candidate = self._unreal_streaming_pool(fingerprint)
            if candidate is not None:
                results.append(replace(
                    candidate,
                    automatically_selected=profile.preset in {
                        "automatic", "maximum_performance"
                    },
                ))
        return tuple(results)

    @staticmethod
    def _unreal_streaming_pool(
        fingerprint: GameFingerprint,
    ) -> OptimizationCandidate | None:
        if not fingerprint.system.vram_gb:
            return None
        root = Path(fingerprint.game_root)
        best: tuple[Path, int] | None = None
        for directory in fingerprint.config_locations:
            folder = Path(directory)
            try:
                folder.relative_to(root)
            except ValueError:
                continue
            for path in folder.glob("*.ini"):
                try:
                    if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
                        continue
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                match = _UNREAL_POOL.search(text)
                if match:
                    current = int(match.group("value"))
                    if best is None or current > best[1]:
                        best = (path, current)
        if best is None:
            return None
        path, current = best
        safe_pool = max(256, int(fingerprint.system.vram_gb * 1024 * 0.70))
        if current <= safe_pool:
            return None
        return OptimizationCandidate(
            id="unreal_streaming_pool",
            target="VRAM pressure",
            mechanism="Existing Unreal r.Streaming.PoolSize setting",
            source="Detected Unreal config and measured VRAM pressure",
            evidence=(
                f"The existing config sets r.Streaming.PoolSize={current}",
                f"Detected VRAM is {fingerprint.system.vram_gb:.1f} GiB",
            ),
            current_value=str(current),
            proposed_value=str(safe_pool),
            expected_effect="Reduce the configured texture streaming pool to leave VRAM headroom",
            quality_impact="Textures may stream more often or use lower mip levels",
            risk="Moderate; the game may ignore or override this setting",
            reversible=True,
            requires_measurement=True,
            engine_support="Unreal Engine with an existing r.Streaming.PoolSize key",
            api_support="Graphics API independent",
            files_to_modify=(os.fspath(path),),
            automatically_selected=False,
        )


class SettingsConflict(RuntimeError):
    """A setting GameOpti changed now has a third value, chosen outside GameOpti."""

    def __init__(self, settings: list[str]) -> None:
        self.settings = tuple(settings)
        super().__init__(
            f"Manual change detected in the game settings: {', '.join(self.settings)}. "
            "Automatic revert is paused and the settings file was not changed. Record a new baseline."
        )


def _setting_value(setting: Mapping[str, str], data: bytes) -> str | None:
    if not setting.get("configAdapter"):  # unreal_streaming_pool has no adapter
        matches = list(_UNREAL_POOL.finditer(data.decode("utf-8", errors="replace")))
        return matches[0].group("value") if len(matches) == 1 else None
    if setting["configAdapter"] == "cyberpunk_user_settings_json" and setting.get("configKey") == "CrowdDensity":
        # One setting stored twice: a difference between the copies is a manual change.
        values = {
            read_setting_for_adapter(setting["configAdapter"], data, section=section, key="CrowdDensity")
            for section in ("/gameplay/performance", "/graphics/performance")
        }
        return values.pop() if len(values) == 1 else None
    return read_setting_for_adapter(
        setting["configAdapter"], data,
        section=setting.get("configSection", ""), key=setting.get("configKey", ""),
    )


def _changed_by_user(data: bytes, settings: list[Mapping[str, str]], allowed: tuple[str, ...]) -> list[str]:
    """Settings whose present value is none of the ``allowed`` manifest values."""
    return [
        str(setting.get("settingLabel") or setting.get("configKey") or "r.Streaming.PoolSize")
        for setting in settings
        if _setting_value(setting, data) not in {str(setting.get(name, "")) for name in allowed}
    ]


def _restore_settings(data: bytes, settings: list[Mapping[str, str]]) -> bytes:
    """Put back only the keys GameOpti changed; everything else stays as it is now."""
    conflicts = _changed_by_user(data, settings, ("currentValue", "proposedValue"))
    if conflicts:
        raise SettingsConflict(conflicts)
    for setting in settings:
        current, proposed = str(setting["currentValue"]), str(setting["proposedValue"])
        if _setting_value(setting, data) == current:
            continue
        adapter = setting.get("configAdapter")
        section, key = setting.get("configSection", ""), setting.get("configKey", "")
        try:
            if adapter == "cyberpunk_user_settings_json":
                data = replace_json_option(data, section=section, key=key, current=proposed, proposed=current)
            elif adapter == "dl2_video_scr":
                data = replace_dl2_setting(data, key=key, current=proposed, proposed=current)
            elif adapter:
                data = replace_existing_setting(data, section=section, key=key, current=proposed, proposed=current)
            else:
                text = data.decode("utf-8")
                match = next(_UNREAL_POOL.finditer(text))
                data = (text[: match.start("value")] + current + text[match.end("value"):]).encode("utf-8")
        except (RuntimeError, ValueError) as error:
            raise SettingsConflict([str(setting.get("settingLabel") or key)]) from error
    return data


class _RollbackFailed(RuntimeError):
    """A written config file could not be put back; its manifest must be kept."""


@dataclass(frozen=True)
class BundleFile:
    original_path: Path
    path: Path
    before: bytes
    after: bytes
    mode: int


# Shorter recordings, or ones of very different length, do not compare.
_MIN_COMPARISON_SECONDS = 30.0
_MIN_DURATION_RATIO = 0.5


def _seconds(measurement: PerformanceMeasurement) -> float:
    return float(measurement.selected_duration_seconds or measurement.duration_seconds or 0)


def measurement_mismatch(
    before: PerformanceMeasurement, after: PerformanceMeasurement, *, ignore: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Why two recordings cannot be compared. Facts a recording lacks are not judged."""
    differences = [
        name for name in before.capture.keys() & after.capture.keys()
        if name not in ignore and before.capture[name] != after.capture[name]
    ]
    old, new = _seconds(before), _seconds(after)
    if old and new and (min(old, new) < _MIN_COMPARISON_SECONDS or min(old, new) < max(old, new) * _MIN_DURATION_RATIO):
        differences.append("duration")
    return tuple(sorted(differences))


def settings_bundle_verdict(
    before: PerformanceMeasurement, after: PerformanceMeasurement, *, fps_cap: int = 0,
    ignore: tuple[str, ...] = (),
) -> dict[str, Any]:
    def metrics(measurement: PerformanceMeasurement) -> dict[str, float | None]:
        values = {
            "averageFps": measurement.average_fps,
            "onePercentLowFps": measurement.one_percent_low_fps,
            "stuttersPerMinute": measurement.readings.get("stuttersPerMinute"),
        }
        return {
            key: value if value is not None and math.isfinite(value) and value >= 0 else None
            for key, value in values.items()
        }

    old, new = metrics(before), metrics(after)
    before_avg, after_avg = old["averageFps"], new["averageFps"]
    before_low, after_low = old["onePercentLowFps"], new["onePercentLowFps"]
    before_stutter, after_stutter = old["stuttersPerMinute"], new["stuttersPerMinute"]
    reason = "insufficient_data"
    keep = False
    mismatch = measurement_mismatch(before, after, ignore=ignore)
    if (
        not mismatch and before.available and after.available and before.recorder == after.recorder
        and before_avg and after_avg and before_low and after_low
    ):
        # A new FPS limit lowers the frame rate on purpose: compare up to the limit.
        avg = after_avg / (min(before_avg, fps_cap) if fps_cap else before_avg)
        low = after_low / (min(before_low, fps_cap) if fps_cap else before_low)
        stutter_gain = stutter_loss = False
        if before_stutter is not None and after_stutter is not None:
            # A rate change counts only if it is at least two stutters in the shorter run.
            shortest = min(_seconds(before) or 60.0, _seconds(after) or 60.0)
            floor = max(2.0, 120.0 / max(shortest, 1.0), before_stutter * 0.20)
            stutter_gain = before_stutter - after_stutter >= floor
            stutter_loss = after_stutter - before_stutter >= floor
        if avg <= 0.95 or low <= 0.95 or stutter_loss:
            reason = "regression"
        elif avg >= 1.05:
            keep, reason = True, "average_gain"
        elif low >= 1.10 or stutter_gain:
            keep, reason = True, "smoother"
        else:
            reason = "no_clear_gain"
    return {"keep": keep, "reason": reason, "before": old, "after": new, "mismatch": list(mismatch)}


class OptimizationChangeService:
    def __init__(
        self,
        data_root: Path,
        *,
        process_checker: Callable[[Game], bool] | None = None,
    ) -> None:
        self._data_root = Path(data_root)
        self._process_checker = process_checker or self._game_process_running

    @contextmanager
    def _change_lock(self, game: Game):
        directory = self._data_root / str(game.steam_app_id or game.id)
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / ".change.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield directory

    def apply_bundle(
        self,
        game: Game,
        candidates: tuple[OptimizationCandidate, ...],
        *,
        game_running: bool = False,
        compare: bool = True,
    ) -> dict[str, Any]:
        with self._change_lock(game) as root:
            self._require_game_closed(game, game_running)
            if self.active_change(game) is not None:
                raise RuntimeError("Finish the current comparison cycle before applying another change")
            if not candidates:
                raise ValueError("This settings plan has no changes")
            modes = {candidate.setting_id for candidate in candidates}
            if {"dlss_mode", "fsr_mode"} <= modes:
                raise ValueError("DLSS and FSR cannot be enabled together")
            files: dict[Path, BundleFile] = {}
            for candidate in candidates:
                if not candidate.config_adapter or not candidate.setting_id or len(candidate.files_to_modify) != 1:
                    raise ValueError("This candidate does not modify a supported config file")
                path = Path(candidate.files_to_modify[0])
                target = self._bundle_target(game, path)
                entry = files.get(target)
                if entry is None:
                    original = target.read_bytes()
                    entry = BundleFile(path, target, original, original, target.stat().st_mode)
                updated = replace_setting_for_adapter(
                    candidate.config_adapter, entry.after, section=candidate.config_section,
                    key=candidate.config_key, current=candidate.current_value,
                    proposed=candidate.proposed_value, setting_id=candidate.setting_id,
                    app_id=str(game.steam_app_id or ""), path=target,
                )
                files[target] = replace(entry, after=updated)
            change_id = uuid4().hex
            directory = root / change_id
            directory.mkdir(exist_ok=False)
            manifest = {
                "schema_version": 2,
                "kind": "settings_bundle",
                "id": change_id,
                "game_id": game.id,
                "app_id": str(game.steam_app_id or game.id),
                "created_at": datetime.now(UTC).isoformat(),
                "state": "applied",
                "settings": [candidate.to_dict() for candidate in candidates],
                "files": [],
            }
            for index, entry in enumerate(files.values()):
                backup = directory / f"original-{index}"
                self._atomic_write(backup, entry.before, 0o600)
                if backup.read_bytes() != entry.before:
                    raise RuntimeError("Optimization backup hash verification failed")
                manifest["files"].append({
                    "path": os.fspath(entry.original_path),
                    "resolved_path": os.fspath(entry.path),
                    "backup": backup.name,
                    "before_sha256": hashlib.sha256(entry.before).hexdigest(),
                    "after_sha256": hashlib.sha256(entry.after).hexdigest(),
                    "written": False,  # set before the write starts
                })
            # Written before the first config file: after a crash or power loss the
            # package can still be reverted, key by key, from this record.
            journal = directory / "manifest.json"
            self._atomic_json(journal, manifest)
            records = {record["resolved_path"]: record for record in manifest["files"]}

            def starting(entry: BundleFile) -> None:
                records[os.fspath(entry.path)]["written"] = True
                self._atomic_json(journal, manifest)

            def stranded(paths: list[Path]) -> None:
                for record in manifest["files"]:
                    record["written"] = Path(record["resolved_path"]) in paths
                self._atomic_json(journal, manifest)

            try:
                self._commit_bundle(game, tuple(files.values()), journal, manifest, starting, stranded)
            except _RollbackFailed:
                raise
            except Exception:
                # Nothing of ours is left in the files; a change made meanwhile by
                # someone else must not be "reverted" later.
                journal.unlink(missing_ok=True)
                raise
            if not compare:
                manifest.update(state="kept", kept_at=datetime.now(UTC).isoformat())
                self._atomic_json(journal, manifest)
            return manifest

    def _bundle_target(self, game: Game, path: Path) -> Path:
        if path.is_symlink():
            raise ValueError("Config symlinks are not modified")
        resolved = path.resolve(strict=True)
        if not resolved.is_file() or not is_allowed_config_path(game, resolved):
            raise ValueError("Config path is outside the game or its Proton prefix")
        return resolved

    def _require_game_closed(self, game: Game, game_running: bool = False) -> None:
        if game_running or self._process_checker(game):
            raise RuntimeError("The game is running")
        if game.update_in_progress:
            raise RuntimeError("Steam is updating the game")

    def _commit_bundle(
        self, game: Game, files: tuple[BundleFile, ...], manifest_path: Path,
        manifest: dict[str, Any],
        starting: Callable[[BundleFile], None] | None = None,
        stranded: Callable[[list[Path]], None] | None = None,
    ) -> None:
        def verify(entry: BundleFile, expected: bytes) -> None:
            if self._bundle_target(game, entry.original_path) != entry.path or entry.path.read_bytes() != expected:
                raise RuntimeError("The config changed while it was being saved")

        for entry in files:
            verify(entry, entry.before)
        attempted = []
        try:
            for entry in files:
                self._require_game_closed(game)
                verify(entry, entry.before)
                if starting is not None:
                    starting(entry)
                attempted.append(entry)
                self._atomic_write(entry.path, entry.after, entry.mode)
                verify(entry, entry.after)
            for entry in files:
                verify(entry, entry.after)
            self._atomic_json(manifest_path, manifest)
        except BaseException:
            rollback_failed = []
            for entry in reversed(attempted):
                try:
                    current = entry.path.read_bytes()
                    if current != entry.before:
                        verify(entry, entry.after)
                        self._atomic_write(entry.path, entry.before, entry.mode)
                    verify(entry, entry.before)
                except (OSError, RuntimeError, ValueError):
                    rollback_failed.append(entry.path)
            if rollback_failed:
                if stranded is not None:
                    stranded(rollback_failed)
                raise _RollbackFailed("The settings transaction could not restore every config file")
            raise

    def _applied_bundle_file(
        self, game: Game, record: Mapping[str, str], settings: list[Mapping[str, Any]],
        allowed: tuple[str, ...] = ("proposedValue",),
    ) -> tuple[Path, Path, bytes]:
        """The config file as it is now, checked only for the keys GameOpti changed."""
        path = Path(record["path"])
        target = self._bundle_target(game, path)
        if str(target) != record["resolved_path"]:
            raise RuntimeError("The config file was moved")
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != record["after_sha256"]:
            conflicts = _changed_by_user(data, self._file_settings(settings, record), allowed)
            if conflicts:
                raise SettingsConflict(conflicts)
        return path, target, data

    @staticmethod
    def _written_files(manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
        return [record for record in manifest["files"] if record.get("written", True)]

    @staticmethod
    def _file_settings(
        settings: list[Mapping[str, Any]], record: Mapping[str, str],
    ) -> list[Mapping[str, Any]]:
        return [item for item in settings if record["path"] in item.get("filesToModify", ())]

    def _close_conflicting(self, manifest_path: Path, manifest: dict[str, Any], error: SettingsConflict) -> None:
        """End the pending test without writing, so that a new baseline can be recorded."""
        manifest.update(state="conflict", conflict=list(error.settings),
                        conflict_at=datetime.now(UTC).isoformat())
        manifest.pop("comparison", None)
        self._atomic_json(manifest_path, manifest)

    def close_conflicting_change(self, game: Game, change_id: str, error: SettingsConflict) -> None:
        if not re.fullmatch(r"[a-f0-9]{32}", change_id):
            raise ValueError("Optimization change ID is invalid")
        with self._change_lock(game) as root:
            path = root / change_id / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if manifest.get("game_id") == game.id and manifest.get("state") == "conflict":
                return
            if manifest.get("game_id") != game.id or manifest.get("state") not in {"applied", "kept"}:
                raise ValueError("Optimization change manifest is not applicable")
            self._close_conflicting(path, manifest, error)

    def _revert_bundle(
        self, game: Game, directory: Path, manifest: dict[str, Any],
        comparison: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        self._require_game_closed(game)
        files = []
        for record in self._written_files(manifest):
            path, target, before = self._applied_bundle_file(
                game, record, manifest["settings"], ("currentValue", "proposedValue"),
            )
            backup = directory / record["backup"]
            if backup.parent != directory or backup.is_symlink():
                raise ValueError("Optimization backup path is invalid")
            original = backup.read_bytes()
            if hashlib.sha256(original).hexdigest() != record["before_sha256"]:
                raise RuntimeError("Optimization backup hash verification failed")
            if hashlib.sha256(before).hexdigest() != record["after_sha256"]:
                original = _restore_settings(before, self._file_settings(manifest["settings"], record))
            files.append(BundleFile(path, target, before, original, target.stat().st_mode))
        manifest.update(state="reverted", reverted_at=datetime.now(UTC).isoformat())
        if comparison is not None:
            manifest["comparison"] = dict(comparison)
        elif "comparison" in manifest:
            manifest["comparison"] = {**manifest["comparison"], "reason": "manual_revert"}
        self._commit_bundle(game, tuple(files), directory / "manifest.json", manifest)
        return manifest

    def check_bundle(self, game: Game, manifest: Mapping[str, Any], *, reverting: bool = False) -> None:
        """Raise if a settings bundle could not be kept or reverted now; writes nothing."""
        directory = self._data_root / str(game.steam_app_id or game.id) / str(manifest["id"])
        for record in self._written_files(manifest):
            _, _, data = self._applied_bundle_file(
                game, record, manifest["settings"], ("currentValue", "proposedValue"),
            )
            if not reverting and hashlib.sha256(data).hexdigest() != record["after_sha256"] \
                    and _changed_by_user(data, self._file_settings(manifest["settings"], record), ("proposedValue",)):
                raise RuntimeError(
                    "Some tested settings were already restored in the game. "
                    "Revert the settings bundle and record a new baseline."
                )
            backup = directory / record["backup"]
            if (backup.parent != directory or backup.is_symlink()
                    or hashlib.sha256(backup.read_bytes()).hexdigest() != record["before_sha256"]):
                raise RuntimeError("Optimization backup hash verification failed")

    def latest_settings_bundle(self, game: Game) -> dict[str, Any]:
        return self.latest_bundle(game, "settings_bundle")

    def latest_bundle(self, game: Game, kind: str) -> dict[str, Any]:
        root = self._data_root / str(game.steam_app_id or game.id)
        latest: dict[str, Any] = {}
        for path in root.glob("*/manifest.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (value.get("game_id") == game.id and value.get("kind") == kind
                    and (value.get("created_at", ""), value.get("id", ""))
                    >= (latest.get("created_at", ""), latest.get("id", ""))):
                latest = value
        return latest

    def apply(
        self,
        game: Game,
        candidate: OptimizationCandidate,
        *,
        game_running: bool = False,
    ) -> dict[str, Any]:
        with self._change_lock(game):
            return self._apply(game, candidate, game_running)

    def _apply(
        self, game: Game, candidate: OptimizationCandidate, game_running: bool,
    ) -> dict[str, Any]:
        if game_running or self._process_checker(game):
            raise RuntimeError("The game is running")
        if game.update_in_progress:
            raise RuntimeError("Steam is updating the game")
        if self.active_change(game) is not None:
            raise RuntimeError(
                "Finish the current comparison cycle before applying another change"
            )
        settings_change = bool(candidate.config_adapter and candidate.setting_id)
        if (
            not settings_change
            and candidate.id != "unreal_streaming_pool"
        ) or len(candidate.files_to_modify) != 1:
            raise ValueError("This candidate does not modify a supported config file")
        root = game.install_path.resolve(strict=True)
        path = Path(candidate.files_to_modify[0])
        if path.is_symlink():
            raise ValueError("Config symlinks are not modified")
        resolved = path.resolve(strict=True)
        if settings_change:
            if not is_allowed_config_path(game, resolved):
                raise ValueError("Config path is outside the game or its Proton prefix")
            try:
                relative = resolved.relative_to(root).as_posix()
            except ValueError:
                relative = ""
        else:
            try:
                relative = resolved.relative_to(root).as_posix()
            except ValueError as error:
                raise ValueError("Config path is outside the game root") from error
        before = resolved.read_bytes()
        before_hash = hashlib.sha256(before).hexdigest()
        if settings_change:
            if not candidate.config_sha256 or before_hash != candidate.config_sha256:
                raise RuntimeError("The config changed after analysis")
            updated = replace_setting_for_adapter(
                candidate.config_adapter,
                before,
                section=candidate.config_section,
                key=candidate.config_key,
                current=candidate.current_value,
                proposed=candidate.proposed_value,
                setting_id=candidate.setting_id,
                app_id=str(game.steam_app_id or ""),
                path=resolved,
            )
        else:
            text = before.decode("utf-8")
            matches = list(_UNREAL_POOL.finditer(text))
            if len(matches) != 1 or matches[0].group("value") != candidate.current_value:
                raise RuntimeError("The config changed after analysis")
            match = matches[0]
            updated = (
                text[: match.start("value")]
                + candidate.proposed_value
                + text[match.end("value") :]
            ).encode("utf-8")
        if self._process_checker(game) or game.update_in_progress:
            raise RuntimeError("The game started or Steam began updating it")
        change_id = uuid4().hex
        directory = self._data_root / str(game.steam_app_id or game.id) / change_id
        directory.mkdir(parents=True, exist_ok=False)
        backup = directory / "original"
        backup.write_bytes(before)
        shutil.copystat(resolved, backup, follow_symlinks=False)
        after_hash = hashlib.sha256(updated).hexdigest()
        manifest = {
            "schema_version": 1,
            "id": change_id,
            "game_id": game.id,
            "app_id": str(game.steam_app_id or game.id),
            "candidate_id": candidate.id,
            "game_root": os.fspath(root),
            "relative_path": relative,
            "target_path": os.fspath(resolved) if settings_change else "",
            "backup": "original",
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "current_value": candidate.current_value,
            "proposed_value": candidate.proposed_value,
            "setting_id": candidate.setting_id,
            "setting_label": candidate.setting_label,
            "config_section": candidate.config_section,
            "config_key": candidate.config_key,
            "config_adapter": candidate.config_adapter,
            "created_at": datetime.now(UTC).isoformat(),
            "state": "applied",
        }
        original_mode = resolved.stat().st_mode
        if settings_change:
            if hashlib.sha256(backup.read_bytes()).hexdigest() != before_hash:
                raise RuntimeError("Optimization backup hash verification failed")
            if resolved.is_symlink() or hashlib.sha256(resolved.read_bytes()).hexdigest() != before_hash:
                raise RuntimeError("The config changed after analysis")
        try:
            self._atomic_write(resolved, updated, original_mode)
            if hashlib.sha256(resolved.read_bytes()).hexdigest() != after_hash:
                raise RuntimeError("Config hash verification failed")
            if settings_change and self._read_setting_value(
                candidate.config_adapter,
                resolved,
                candidate.config_section,
                candidate.config_key,
            ) != candidate.proposed_value:
                raise RuntimeError("The modified setting failed read-back verification")
            self._atomic_json(directory / "manifest.json", manifest)
        except BaseException:
            self._atomic_write(resolved, before, original_mode)
            if hashlib.sha256(resolved.read_bytes()).hexdigest() != before_hash:
                raise RuntimeError("The original config could not be restored")
            raise
        return manifest

    def revert(
        self, game: Game, change_id: str, *, comparison: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._change_lock(game) as root:
            try:
                return self._revert(game, change_id, comparison)
            except SettingsConflict as error:
                path = root / change_id / "manifest.json"
                self._close_conflicting(path, json.loads(path.read_text(encoding="utf-8")), error)
                raise

    def _revert(
        self, game: Game, change_id: str, comparison: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[a-f0-9]{32}", change_id):
            raise ValueError("Optimization change ID is invalid")
        directory = self._data_root / str(game.steam_app_id or game.id) / change_id
        manifest_path = directory / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("game_id") != game.id:
            raise ValueError("Optimization change manifest is not applicable")
        if manifest.get("kind") == "settings_bundle":
            if manifest.get("state") == "applied" or (
                manifest.get("state") == "kept" and self.active_change(game) is None
                and self.latest_settings_bundle(game).get("id") == change_id
            ):
                return self._revert_bundle(game, directory, manifest, comparison)
        if manifest.get("state") != "applied":
            raise ValueError("Optimization change manifest is not applicable")
        root = game.install_path.resolve(strict=True)
        adapter = manifest.get("config_adapter")
        path = Path(str(manifest.get("target_path") or "")) if adapter else root / manifest["relative_path"]
        if path.is_symlink():
            raise ValueError("Config symlinks are not modified")
        target = path.resolve(strict=True)
        if adapter:
            if not is_allowed_config_path(game, target):
                raise ValueError("Config path is outside the game or its Proton prefix")
        else:
            target.relative_to(root)
        present = target.read_bytes()
        original = (directory / str(manifest["backup"])).read_bytes()
        if hashlib.sha256(original).hexdigest() != manifest["before_sha256"]:
            raise RuntimeError("Optimization backup hash verification failed")
        if hashlib.sha256(present).hexdigest() != manifest["after_sha256"]:
            original = _restore_settings(present, [{
                "configAdapter": adapter or "", "configSection": manifest.get("config_section", ""),
                "configKey": manifest.get("config_key", ""), "settingLabel": manifest.get("setting_label", ""),
                "currentValue": manifest["current_value"], "proposedValue": manifest["proposed_value"],
            }])
        self._atomic_write(target, original, target.stat().st_mode)
        if target.read_bytes() != original:
            raise RuntimeError("Restored config hash verification failed")
        if manifest.get("config_adapter") and self._read_setting_value(
            str(manifest.get("config_adapter") or ""),
            target,
            str(manifest.get("config_section") or ""),
            str(manifest.get("config_key") or ""),
        ) != str(manifest.get("current_value") or ""):
            raise RuntimeError("The restored setting failed read-back verification")
        manifest["state"] = "reverted"
        manifest["reverted_at"] = datetime.now(UTC).isoformat()
        self._atomic_json(manifest_path, manifest)
        return manifest

    def keep(
        self,
        game: Game,
        change_id: str,
        *,
        comparison: Mapping[str, Any] | None = None,
        before_measurement: Mapping[str, Any] | None = None,
        after_measurement: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._change_lock(game) as root:
            manifest_path = root / str(change_id) / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("game_id") != game.id or manifest.get("state") != "applied":
                raise ValueError("Optimization change manifest is not applicable")
            if manifest.get("kind") == "settings_bundle":
                for record in self._written_files(manifest):
                    self._applied_bundle_file(game, record, manifest["settings"])
            manifest["state"] = "kept"
            manifest["kept_at"] = datetime.now(UTC).isoformat()
            if comparison:
                manifest["comparison"] = dict(comparison)
            if before_measurement:
                manifest["before_measurement"] = dict(before_measurement)
            if after_measurement:
                manifest["after_measurement"] = dict(after_measurement)
            self._atomic_json(manifest_path, manifest)
            return manifest

    def active_change(self, game: Game) -> dict[str, Any] | None:
        root = self._data_root / str(game.steam_app_id or game.id)
        try:
            manifests = tuple(root.glob("*/manifest.json"))
        except OSError:
            return None
        launch = None
        for path in sorted(manifests, key=lambda item: item.parent.name, reverse=True):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                continue
            if value.get("game_id") == game.id and value.get("state") == "applied":
                if value.get("kind") != "launch_bundle":
                    return value
                launch = value
        return launch

    @staticmethod
    def _read_setting_value(
        adapter: str,
        path: Path,
        section: str,
        key: str,
    ) -> str | None:
        return read_config_setting(adapter, path, section=section, key=key)

    def record_runtime_change(
        self,
        game: Game,
        candidate: OptimizationCandidate,
        before: GameOptimizationProfile,
        after: GameOptimizationProfile,
    ) -> dict[str, Any]:
        if self._process_checker(game):
            raise RuntimeError("The game is running")
        if game.update_in_progress:
            raise RuntimeError("Steam is updating the game")
        if self.active_change(game) is not None:
            raise RuntimeError(
                "Finish the current comparison cycle before applying another change"
            )
        change_id = uuid4().hex
        directory = self._data_root / str(game.steam_app_id or game.id) / change_id
        directory.mkdir(parents=True, exist_ok=False)
        manifest = {
            "schema_version": 1,
            "id": change_id,
            "game_id": game.id,
            "app_id": str(game.steam_app_id or game.id),
            "candidate_id": candidate.id,
            "kind": "runtime_profile",
            "before_profile": before.to_dict(),
            "after_profile": after.to_dict(),
            "created_at": datetime.now(UTC).isoformat(),
            "state": "applied",
        }
        self._atomic_json(directory / "manifest.json", manifest)
        return manifest

    def record_measured_change(
        self, game: Game, *, candidate_id: str, workflow_id: str, game_running: bool = False
    ) -> dict[str, Any]:
        """Register a measured-optimization experiment as the active change.

        The files themselves are restored by the measured-optimization store;
        this manifest makes every existing guard (one change at a time, no
        baseline while a test is pending) apply to it."""
        if game_running or self._process_checker(game):
            raise RuntimeError("The game is running")
        if game.update_in_progress:
            raise RuntimeError("Steam is updating the game")
        if self.active_change(game) is not None:
            raise RuntimeError(
                "Finish the current comparison cycle before applying another change"
            )
        change_id = uuid4().hex
        directory = self._data_root / str(game.steam_app_id or game.id) / change_id
        directory.mkdir(parents=True, exist_ok=False)
        manifest = {
            "schema_version": 1, "id": change_id, "game_id": game.id,
            "app_id": str(game.steam_app_id or game.id), "candidate_id": candidate_id,
            "kind": "measured_experiment", "workflow_id": workflow_id,
            "created_at": datetime.now(UTC).isoformat(), "state": "applied",
        }
        self._atomic_json(directory / "manifest.json", manifest)
        return manifest

    def finish_measured_change(self, game: Game, change_id: str, state: str) -> dict[str, Any]:
        if state not in {"kept", "reverted"}:
            raise ValueError("Unsupported measured change state")
        path = self._data_root / str(game.steam_app_id or game.id) / str(change_id) / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("game_id") != game.id or manifest.get("kind") != "measured_experiment":
            raise ValueError("Measured optimization change is not applicable")
        if manifest.get("state") == state:
            return manifest
        if manifest.get("state") != "applied":
            raise ValueError("Measured optimization change is already finished")
        manifest["state"] = state
        manifest[f"{state}_at"] = datetime.now(UTC).isoformat()
        self._atomic_json(path, manifest)
        return manifest

    def record_launch_change(
        self, game: Game, *, key: str, restore_id: str, items: list[dict[str, Any]],
        files: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Launch part of a cause plan. It may accompany a pending settings
        bundle (measured together) and is reverted independently."""
        with self._change_lock(game) as root:
            self._require_game_closed(game)
            active = self.active_change(game)
            if active is not None and active.get("kind") != "settings_bundle":
                raise RuntimeError("Finish the current comparison cycle before applying another change")
            change_id = uuid4().hex
            (root / change_id).mkdir(exist_ok=False)
            manifest = {
                "schema_version": 1, "kind": "launch_bundle", "id": change_id, "game_id": game.id,
                "app_id": str(game.steam_app_id or game.id), "key": key, "restore_id": restore_id,
                "items": items, "files": files, "created_at": datetime.now(UTC).isoformat(), "state": "applied",
            }
            self._atomic_json(root / change_id / "manifest.json", manifest)
            return manifest

    def launch_change(self, game: Game, change_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[a-f0-9]{32}", change_id):
            raise ValueError("Optimization change ID is invalid")
        path = self._data_root / str(game.steam_app_id or game.id) / change_id / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if (manifest.get("game_id") != game.id or manifest.get("kind") != "launch_bundle"
                or manifest.get("state") not in {"applied", "kept"}):
            raise ValueError("Optimization change manifest is not applicable")
        return manifest

    def update_launch_change(self, game: Game, change_id: str, **values: Any) -> dict[str, Any]:
        with self._change_lock(game) as root:
            manifest = self.launch_change(game, change_id)
            if values.get("state") == "reverted" and "comparison" not in values and "comparison" in manifest:
                values["comparison"] = {**manifest["comparison"], "reason": "manual_revert"}
            manifest.update(values)
            self._atomic_json(root / change_id / "manifest.json", manifest)
            return manifest

    def finish_launch_change(
        self, game: Game, change_id: str, state: str, *, comparison: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        values: dict[str, Any] = {"state": state, f"{state}_at": datetime.now(UTC).isoformat()}
        if comparison is not None:
            values["comparison"] = dict(comparison)
        return self.update_launch_change(game, change_id, **values)

    def runtime_change(self, game: Game, change_id: str) -> dict[str, Any]:
        path = (
            self._data_root
            / str(game.steam_app_id or game.id)
            / str(change_id)
            / "manifest.json"
        )
        value = json.loads(path.read_text(encoding="utf-8"))
        if (
            value.get("game_id") != game.id
            or value.get("kind") != "runtime_profile"
            or value.get("state") != "applied"
        ):
            raise ValueError("Runtime optimization change is not applicable")
        return value

    def mark_runtime_reverted(
        self, game: Game, change_id: str
    ) -> dict[str, Any]:
        manifest = self.runtime_change(game, change_id)
        manifest["state"] = "reverted"
        manifest["reverted_at"] = datetime.now(UTC).isoformat()
        path = (
            self._data_root
            / str(game.steam_app_id or game.id)
            / str(change_id)
            / "manifest.json"
        )
        self._atomic_json(path, manifest)
        return manifest

    @staticmethod
    def _atomic_write(path: Path, data: bytes, mode: int) -> None:
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    @classmethod
    def _atomic_json(cls, path: Path, payload: Mapping[str, Any]) -> None:
        cls._atomic_write(
            path,
            (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            0o600,
        )

    @staticmethod
    def _game_process_running(game: Game) -> bool:
        try:
            root = game.install_path.resolve(strict=True)
        except OSError:
            return False
        proc = Path("/proc")
        try:
            processes = tuple(proc.iterdir())
        except OSError:
            return False
        for process in processes:
            if not process.name.isdecimal():
                continue
            try:
                executable = (process / "exe").resolve(strict=True)
                executable.relative_to(root)
                return True
            except (OSError, ValueError):
                continue
        return False


__all__ = ["GameRecommendationEngine", "OptimizationChangeService", "SettingsConflict"]
