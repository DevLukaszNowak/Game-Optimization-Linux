from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
import json
import logging
from pathlib import Path
from typing import Any, Iterable, Mapping

from game_optimization_linux.models import Game, GameFingerprint


_LOGGER = logging.getLogger(__name__)
_PERFORMANCE_LEVELS = ("low", "medium", "high", "very_high", "extreme")
_QUALITY_LEVELS = ("none", "low", "medium", "high", "very_high")
_CONFIDENCE_LEVELS = ("low", "medium", "high")
_VALUE_KINDS = ("enum", "scalability", "boolean", "integer", "float")
_WRITABLE_FORMATS = {
    "cyberpunk_user_settings_json",
    "dl2_video_scr",
    "unreal_ini",
    "redengine_user_settings",
}
_RECOMMENDATION_BOTTLENECKS = {
    "gpu_bound": "gpu_bottleneck",
    "cpu_bound": "cpu_bottleneck",
    "vram_limited": "vram_pressure",
    "ram_limited": "ram_pressure",
}


@dataclass(frozen=True, slots=True)
class SettingDefinition:
    id: str
    label: str
    category: str
    keys: Mapping[str, tuple[str, ...]]
    keys_verified: bool
    value_kind: str
    values: tuple[str, ...]
    performance_level: str
    performance_estimate: str
    fps_gain_min: float | None
    fps_gain_max: float | None
    quality_level: str
    quality_description: str
    recommended: Mapping[str, str]
    confidence: str
    sources: tuple[str, ...]
    manual: bool = False
    notes: str = ""
    label_pl: str = ""
    category_pl: str = ""
    performance_estimate_pl: str = ""
    quality_description_pl: str = ""

    @property
    def bottlenecks(self) -> tuple[str, ...]:
        return tuple(
            bottleneck
            for key, bottleneck in _RECOMMENDATION_BOTTLENECKS.items()
            if self.recommended.get(key)
        )

    def keys_for(self, config_format: str) -> tuple[str, ...]:
        return tuple(self.keys.get(config_format, ()))


@dataclass(frozen=True, slots=True)
class KnowledgeDocument:
    id: str
    name: str
    engine: str
    kind: str
    steam_app_ids: tuple[str, ...]
    exe_names: tuple[str, ...]
    match_engine: str
    match_engine_version: str
    known_game_only: bool
    config_format: str
    config_path_windows: str
    file_names: tuple[str, ...]
    settings: tuple[SettingDefinition, ...]
    source_path: str = ""

    @property
    def writable(self) -> bool:
        return self.config_format in _WRITABLE_FORMATS

    def match(self, game: Game, fingerprint: GameFingerprint) -> float:
        """Return a selection score, or 0 when this document does not apply."""

        app_id = str(game.steam_app_id or fingerprint.app_id or "")
        executable = Path(fingerprint.main_executable).name.casefold()
        known_game = bool(
            (app_id and app_id in self.steam_app_ids)
            or (executable and executable in self.exe_names)
        )
        if self.known_game_only and not known_game:
            return 0.0
        score = 1.0 if known_game else 0.0
        if self.match_engine:
            engine_matches = fingerprint.engine.value == self.match_engine
            version = self.match_engine_version.strip()
            if version and fingerprint.engine_version:
                engine_matches = (
                    engine_matches and fingerprint.engine_version == version
                )
            if engine_matches:
                confidence = max(0.0, min(1.0, fingerprint.engine.confidence))
                score = max(score, 0.60 + 0.39 * confidence)
        return score


@dataclass(frozen=True, slots=True)
class KnowledgeBase:
    documents: tuple[KnowledgeDocument, ...]
    errors: tuple[str, ...] = ()

    def document(self, document_id: str) -> KnowledgeDocument | None:
        return next(
            (item for item in self.documents if item.id == document_id), None
        )

    def adapter_documents(self) -> tuple[KnowledgeDocument, ...]:
        return tuple(
            item
            for item in self.documents
            if item.kind in {"game", "engine"} and item.writable
        )

    def generic_documents(
        self,
        engine: str,
        game: Game | None = None,
        fingerprint: GameFingerprint | None = None,
    ) -> tuple[KnowledgeDocument, ...]:
        folded = engine.casefold()
        result: list[KnowledgeDocument] = []
        for item in self.documents:
            if item.kind == "game" and item.config_format == "none":
                if game is not None and fingerprint is not None and item.match(game, fingerprint):
                    result.append(item)
                continue
            if item.kind != "generic":
                continue
            engine_match = (
                not item.match_engine
                or item.match_engine.casefold() in {folded, "generic", "any"}
            )
            known_game = bool(
                game is not None
                and fingerprint is not None
                and item.match(game, fingerprint) > 0
            )
            if known_game or (engine_match and not item.known_game_only):
                result.append(item)
        # A game with its own notes never gets generic tips: they would invent
        # options (ray tracing, upscaling) this game does not have.
        if any(item.kind == "game" for item in result):
            result = [item for item in result if item.kind != "generic"]
        return tuple(sorted(result, key=lambda item: item.kind == "generic"))


def load_knowledge_base(
    directory: Path | str | None = None,
    *,
    strict: bool = False,
) -> KnowledgeBase:
    """Load and validate packaged JSON knowledge documents.

    ``strict=True`` raises on the first invalid file. The application uses the
    default non-strict mode so a bad optional research file cannot prevent the
    UI from starting; errors are retained on the returned knowledge base.
    """

    documents: list[KnowledgeDocument] = []
    errors: list[str] = []
    if directory is None:
        root: Any = resources.files("game_optimization_linux").joinpath(
            "data/settings_knowledge"
        )
        entries = sorted(
            (item for item in root.iterdir() if item.name.endswith(".json")),
            key=lambda item: item.name,
        )
    else:
        root = Path(directory)
        entries = sorted(root.glob("*.json"), key=lambda item: item.name)
    for entry in entries:
        try:
            with entry.open("r", encoding="utf-8") as stream:
                payload = json.load(stream)
            document = validate_knowledge_document(payload, source_path=str(entry))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            message = f"{entry}: {error}"
            if strict:
                raise ValueError(message) from error
            _LOGGER.warning("Ignoring invalid settings knowledge file: %s", message)
            errors.append(message)
            continue
        documents.append(document)
    return KnowledgeBase(tuple(documents), tuple(errors))


def validate_knowledge_document(
    payload: Any,
    *,
    source_path: str = "",
) -> KnowledgeDocument:
    if not isinstance(payload, Mapping):
        raise ValueError("knowledge document must be a JSON object")
    version = payload.get("schema_version", 1)
    if not isinstance(version, int) or isinstance(version, bool) or version != 1:
        raise ValueError("unsupported schema_version")
    document_id = _required_text(payload, "id")
    name = _required_text(payload, "name")
    defaults = _known_document_defaults(document_id)
    engine = str(payload.get("engine") or defaults.get("engine") or "Generic")
    kind = str(
        payload.get("kind") or defaults.get("kind") or "game"
    ).strip().casefold()
    if kind not in {"game", "engine", "generic"}:
        raise ValueError("kind must be game, engine, or generic")
    match = payload.get("match")
    match = match if isinstance(match, Mapping) else {}
    config = payload.get("config")
    config = config if isinstance(config, Mapping) else {}
    config_format = str(
        config.get("format") or defaults.get("config_format") or "none"
    ).strip().casefold()
    config_format = _canonical_config_format(config_format, document_id, defaults)
    if config_format != "none" and config_format not in _WRITABLE_FORMATS:
        raise ValueError(f"unsupported config format: {config_format}")
    raw_settings = payload.get("settings")
    if not isinstance(raw_settings, list):
        raise ValueError("settings must be an array")
    settings: list[SettingDefinition] = []
    seen: set[str] = set()
    for raw in raw_settings:
        setting = _parse_setting(raw, config_format, kind)
        if setting.id in seen:
            raise ValueError(f"duplicate setting id: {setting.id}")
        seen.add(setting.id)
        settings.append(setting)
    return KnowledgeDocument(
        id=document_id,
        name=name,
        engine=engine,
        kind=kind,
        steam_app_ids=_text_tuple(
            match.get("steam_app_ids") or defaults.get("steam_app_ids")
        ),
        exe_names=tuple(
            item.casefold()
            for item in _text_tuple(
                match.get("exe_names") or defaults.get("exe_names")
            )
        ),
        match_engine=str(match.get("engine") or defaults.get("match_engine") or ""),
        match_engine_version=str(
            match.get("engine_version")
            or defaults.get("match_engine_version")
            or ""
        ),
        known_game_only=bool(
            match.get(
                "known_game_only",
                defaults.get("known_game_only", False),
            )
        ),
        config_format=config_format,
        config_path_windows=str(config.get("path_windows") or ""),
        file_names=tuple(
            item.casefold()
            for item in _text_tuple(
                config.get("file_names") or defaults.get("file_names")
            )
        ),
        settings=tuple(settings),
        source_path=source_path,
    )


def setting_definition_from_mapping(
    payload: Mapping[str, Any],
    *,
    config_format: str = "none",
    kind: str = "generic",
) -> SettingDefinition:
    """Public helper used by tests and by the research merge tooling."""

    return _parse_setting(payload, config_format, kind)


def _known_document_defaults(document_id: str) -> dict[str, Any]:
    """Defaults for the original research filenames.

    The first research files did not carry `match`/`config.format`. These
    defaults keep them loadable while the merge tooling moves them to the
    canonical schema.
    """

    folded = document_id.casefold()
    if folded == "cyberpunk-2077":
        return {
            "engine": "REDengine 4",
            "kind": "game",
            "steam_app_ids": ("1091500",),
            "exe_names": ("Cyberpunk2077.exe",),
            "match_engine": "REDengine",
            "match_engine_version": "4",
            "known_game_only": True,
            "config_format": "cyberpunk_user_settings_json",
            "file_names": ("usersettings.json",),
        }
    if folded == "dying-light-2":
        return {
            "engine": "C-Engine",
            "kind": "game",
            "steam_app_ids": ("534380",),
            "exe_names": ("DyingLightGame_x64_rwdi.exe",),
            "match_engine": "C-Engine",
            "config_format": "dl2_video_scr",
            "file_names": ("video.scr",),
        }
    if folded == "gta-iv":
        return {
            "engine": "RAGE",
            "kind": "generic",
            "steam_app_ids": ("12210",),
            "exe_names": ("GTAIV.exe", "PlayGTAIV.exe"),
            "match_engine": "RAGE",
            "config_format": "none",
        }
    if folded == "spyro-reignited-trilogy":
        return {
            "engine": "Unreal Engine 4",
            "kind": "game",
            "steam_app_ids": ("996580",),
            "match_engine": "Unreal Engine",
            "config_format": "unreal_ini",
            "file_names": ("gameusersettings.ini", "engine.ini"),
        }
    if folded == "generic-unreal-engine":
        return {
            "engine": "Unreal Engine",
            "kind": "engine",
            "match_engine": "Unreal Engine",
            "config_format": "unreal_ini",
            "file_names": ("gameusersettings.ini", "engine.ini"),
        }
    if folded == "generic-tips":
        return {"engine": "Generic", "kind": "generic", "config_format": "none"}
    return {}


def _canonical_config_format(
    value: str,
    document_id: str,
    defaults: Mapping[str, Any],
) -> str:
    if value in _WRITABLE_FORMATS or value == "none":
        return value
    aliases = {
        "json": (
            "cyberpunk_user_settings_json"
            if document_id.casefold() == "cyberpunk-2077" else "none"
        ),
        "scr": (
            "dl2_video_scr"
            if document_id.casefold() == "dying-light-2" else "none"
        ),
        "video.scr": (
            "dl2_video_scr"
            if document_id.casefold() == "dying-light-2" else "none"
        ),
        "ini": "unreal_ini",
        "unreal": "unreal_ini",
        "binary": "none",
        "mixed": "none",
        "text": "none",
    }
    if value in aliases:
        return aliases[value]
    fallback = str(defaults.get("config_format") or "none")
    return fallback if fallback in _WRITABLE_FORMATS | {"none"} else "none"


def _parse_setting(
    raw: Any,
    config_format: str,
    kind: str,
) -> SettingDefinition:
    if not isinstance(raw, Mapping):
        raise ValueError("setting must be an object")
    setting_id = _required_text(raw, "id")
    label = _required_text(raw, "label")
    category = str(raw.get("category") or "General")
    keys = _parse_keys(raw.get("keys"), config_format)
    keys_verified = raw.get("keys_verified") is True
    value_kind = str(raw.get("value_kind") or "").strip().casefold()
    values = _text_tuple(raw.get("values"))
    if not value_kind:
        value_kind = "enum" if values else "boolean"
    if value_kind not in _VALUE_KINDS:
        raise ValueError(f"{setting_id}: unsupported value_kind {value_kind}")
    if value_kind in {"enum", "scalability", "integer"} and not values:
        if kind != "generic" and config_format != "none":
            raise ValueError(f"{setting_id}: values are required")
    performance_raw = raw.get("performance_cost")
    performance_level, performance_estimate, fps_min, fps_max = _parse_cost(
        performance_raw, setting_id
    )
    quality_raw = raw.get("quality_impact")
    quality_level, quality_description = _parse_quality(quality_raw, setting_id)
    recommended_raw = raw.get("recommended")
    recommended = {
        str(key): str(value)
        for key, value in recommended_raw.items()
        if isinstance(key, str) and value is not None
    } if isinstance(recommended_raw, Mapping) else {}
    confidence = str(raw.get("confidence") or "low").strip().casefold()
    if confidence not in _CONFIDENCE_LEVELS:
        raise ValueError(f"{setting_id}: invalid confidence")
    sources = _text_tuple(raw.get("sources"))
    manual = raw.get("manual", False) is not False or kind == "generic" or config_format == "none"
    if config_format in _WRITABLE_FORMATS and keys_verified:
        if not keys.get(config_format):
            raise ValueError(f"{setting_id}: verified keys are required")
        if value_kind == "boolean" and not values:
            raise ValueError(f"{setting_id}: boolean values are required")
        if value_kind == "scalability" and not values:
            values = ("0", "1", "2", "3", "4")
    return SettingDefinition(
        id=setting_id,
        label=label,
        category=category,
        keys=keys,
        keys_verified=keys_verified,
        value_kind=value_kind,
        values=values,
        performance_level=performance_level,
        performance_estimate=performance_estimate,
        fps_gain_min=fps_min,
        fps_gain_max=fps_max,
        quality_level=quality_level,
        quality_description=quality_description,
        recommended=recommended,
        confidence=confidence,
        sources=sources,
        manual=manual,
        notes=str(raw.get("notes") or ""),
        label_pl=_optional_translation(raw, "label_pl", setting_id),
        category_pl=_optional_translation(raw, "category_pl", setting_id),
        performance_estimate_pl=_optional_translation(performance_raw, "estimate_pl", setting_id),
        quality_description_pl=_optional_translation(quality_raw, "description_pl", setting_id),
    )


def _optional_translation(raw: Any, key: str, setting_id: str) -> str:
    if not isinstance(raw, Mapping) or key not in raw:
        return ""
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{setting_id}: {key} must be a non-empty string")
    return value.strip()


def _parse_keys(
    raw: Any,
    config_format: str,
) -> dict[str, tuple[str, ...]]:
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, tuple[str, ...]] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            values = (value,)
        elif isinstance(value, (list, tuple)):
            values = tuple(str(item) for item in value if str(item).strip())
        else:
            continue
        if values:
            result[str(key)] = values
    if config_format and config_format not in result:
        for alias in ("json", "scr", "ini"):
            if alias in result:
                result[config_format] = result[alias]
                break
    return result


def _parse_cost(
    raw: Any,
    setting_id: str,
) -> tuple[str, str, float | None, float | None]:
    if isinstance(raw, str):
        level = raw.strip().casefold()
        estimate = ""
        minimum = maximum = None
    elif isinstance(raw, Mapping):
        level = str(raw.get("level") or "medium").strip().casefold()
        estimate = str(raw.get("estimate") or "")
        minimum = _optional_float(raw.get("fps_gain_min"))
        maximum = _optional_float(raw.get("fps_gain_max"))
    else:
        level = "medium"
        estimate = ""
        minimum = maximum = None
    if level not in _PERFORMANCE_LEVELS:
        raise ValueError(f"{setting_id}: invalid performance_cost level")
    return level, estimate, minimum, maximum


def _parse_quality(raw: Any, setting_id: str) -> tuple[str, str]:
    if isinstance(raw, str):
        level = raw.strip().casefold()
        description = ""
    elif isinstance(raw, Mapping):
        level = str(raw.get("level") or "medium").strip().casefold()
        description = str(raw.get("description") or "")
    else:
        level = "medium"
        description = ""
    if level not in _QUALITY_LEVELS:
        raise ValueError(f"{setting_id}: invalid quality_impact level")
    return level, description


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _required_text(payload: Mapping[str, Any], key: str) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _text_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value if str(item).strip())
    return ()


def rank_weight(level: str) -> int:
    try:
        return _PERFORMANCE_LEVELS.index(level) + 1
    except ValueError:
        return 2


def quality_weight(level: str) -> float:
    weights = {"none": 0.5, "low": 1.0, "medium": 2.0, "high": 3.0, "very_high": 4.0}
    return weights.get(level, 2.0)


def recommendation_sort_key(
    performance_level: str,
    quality_level: str,
    fps_gain_min: float | None = None,
    fps_gain_max: float | None = None,
) -> tuple[float, float, float, float]:
    """Sort key: highest estimated gain per unit of visual cost first."""

    gain = rank_weight(performance_level)
    visual = quality_weight(quality_level)
    estimate = max(
        (value for value in (fps_gain_min, fps_gain_max) if value is not None),
        default=0.0,
    )
    return (gain / visual, gain, -visual, estimate)


__all__ = [
    "KnowledgeBase",
    "KnowledgeDocument",
    "SettingDefinition",
    "load_knowledge_base",
    "quality_weight",
    "rank_weight",
    "recommendation_sort_key",
    "setting_definition_from_mapping",
    "validate_knowledge_document",
]
