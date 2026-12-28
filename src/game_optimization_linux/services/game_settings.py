from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import math
import os
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from game_optimization_linux.models import (
    BottleneckAnalysis,
    DetectedGameSetting,
    FrameRateAnalysis,
    Game,
    GameFingerprint,
    GameSettingsAnalysis,
    OptimizationCandidate,
    PerformanceMeasurement,
)
from .remaster_text import say
from .settings_formats import (
    parse_dl2_assignments,
    json_options,
    parse_json_options,
    read_setting_for_adapter,
    replace_setting_for_adapter,
)
from .settings_knowledge import (
    KnowledgeBase,
    KnowledgeDocument,
    SettingDefinition,
    load_knowledge_base,
    quality_weight,
    rank_weight,
    recommendation_sort_key,
)


_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_ASSIGNMENT = re.compile(
    r"^(?P<prefix>\s*(?P<key>[^#;=\s][^=]*?)\s*=\s*)"
    r"(?P<value>[^;#\r\n]*?)(?P<suffix>\s*(?:[;#].*)?)$"
)
_MAX_CONFIG_SIZE = 2 * 1024 * 1024
_POLISH_TIP_VALUES = {
    "false": "Wył.",
    "Off": "Wył.",
    "On": "Wł.",
    "Low": "Niskie",
    "Medium": "Średnie",
    "High": "Wysokie",
    "Ultra": "Ultra",
    "Quality": "Jakość",
}
_POLISH_GAIN_LEVELS = {
    "low": "Niewielki",
    "medium": "Umiarkowany",
    "high": "Duży",
    "very_high": "Bardzo duży",
    "extreme": "Wyjątkowo duży",
}
_POLISH_QUALITY_LEVELS = {
    "none": "Brak",
    "low": "Niski",
    "medium": "Średni",
    "high": "Wysoki",
    "very_high": "Bardzo wysoki",
}


@dataclass(frozen=True, slots=True)
class SettingRule:
    id: str
    label: str
    category: str
    keys: tuple[str, ...]
    value_kind: str
    bottlenecks: tuple[str, ...]
    performance_impact: str
    quality_impact: str
    confidence: str
    values: tuple[str, ...] = ()
    performance_estimate: str = ""
    fps_gain_min: float | None = None
    fps_gain_max: float | None = None
    quality_description: str = ""
    recommended: Mapping[str, str] = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    keys_verified: bool = False
    manual: bool = False
    label_pl: str = ""
    category_pl: str = ""
    performance_estimate_pl: str = ""
    quality_description_pl: str = ""

    @property
    def writable(self) -> bool:
        return self.keys_verified is True and not self.manual and bool(self.keys)

    @property
    def display_label(self) -> str:
        return say(self.label, self.label_pl or self.label)

    @property
    def display_category(self) -> str:
        return say(self.category, self.category_pl or self.category)

    @property
    def display_quality_description(self) -> str:
        return say(self.quality_description, self.quality_description_pl or self.quality_description)

    @classmethod
    def from_definition(
        cls,
        definition: SettingDefinition,
        config_format: str,
    ) -> SettingRule | None:
        keys = definition.keys_for(config_format)
        if definition.manual or definition.keys_verified is not True or not keys:
            return None
        return cls._build(definition, keys)

    @classmethod
    def manual_tip(cls, definition: SettingDefinition) -> SettingRule:
        return cls._build(definition, ())

    @classmethod
    def _build(cls, definition: SettingDefinition, keys: tuple[str, ...]) -> SettingRule:
        return cls(
            id=definition.id,
            label=definition.label,
            category=definition.category,
            keys=keys,
            value_kind=definition.value_kind,
            bottlenecks=definition.bottlenecks,
            performance_impact=definition.performance_level,
            quality_impact=definition.quality_level,
            confidence=definition.confidence,
            values=definition.values,
            performance_estimate=definition.performance_estimate,
            fps_gain_min=definition.fps_gain_min,
            fps_gain_max=definition.fps_gain_max,
            quality_description=definition.quality_description,
            recommended=definition.recommended,
            sources=definition.sources,
            keys_verified=definition.keys_verified,
            manual=definition.manual,
            label_pl=definition.label_pl,
            category_pl=definition.category_pl,
            performance_estimate_pl=definition.performance_estimate_pl,
            quality_description_pl=definition.quality_description_pl,
        )


@dataclass(frozen=True, slots=True)
class ConfigValue:
    path: Path
    adapter: str
    section: str
    key: str
    value: str
    rule: SettingRule
    sha256: str


class ConfigAdapter:
    id = ""
    engine = ""
    engine_version = ""
    format_id = ""
    rules: tuple[SettingRule, ...] = ()
    file_names: tuple[str, ...] = ()

    def __init__(
        self,
        *,
        document: KnowledgeDocument | None = None,
        rules: Iterable[SettingRule] | None = None,
    ) -> None:
        self.document = document
        if document is not None:
            self.id = self.id or document.config_format
            self.engine = document.match_engine or self.engine
            self.engine_version = document.match_engine_version
            if document.file_names:
                self.file_names = document.file_names
        if rules is not None:
            self.rules = tuple(rules)

    def match(self, game: Game, fingerprint: GameFingerprint) -> float:
        if self.document is not None:
            return self.document.match(game, fingerprint)
        return 0.70 if self.engine and fingerprint.engine.value == self.engine else 0.0

    def discover(self, game: Game, fingerprint: GameFingerprint) -> tuple[Path, ...]:
        paths: list[Path] = []
        for raw in fingerprint.config_locations:
            directory = Path(raw)
            try:
                entries = tuple(directory.iterdir())
            except OSError:
                continue
            for path in entries:
                if path.name.casefold() in self.file_names:
                    paths.append(path)
        for root in proton_user_roots(game):
            try:
                for path in root.rglob("*"):
                    if len(paths) >= 64:
                        break
                    if path.name.casefold() in self.file_names:
                        paths.append(path)
            except OSError:
                continue
        unique: dict[str, Path] = {}
        for path in paths:
            try:
                resolved = path.resolve(strict=True)
                if (
                    resolved.is_file()
                    and not path.is_symlink()
                    and resolved.stat().st_size <= _MAX_CONFIG_SIZE
                    and is_allowed_config_path(game, resolved)
                ):
                    unique[os.fspath(resolved)] = resolved
            except OSError:
                continue
        return tuple(sorted(unique.values(), key=lambda item: os.fspath(item)))

    def parse(self, text: str) -> tuple[tuple[str, str, str], ...]:
        return parse_assignments(text)

    def _entries(self, text: str):
        parsed = self.parse(text)
        if not parsed:
            raise ValueError("Unsupported text configuration")
        for section, key, value in parsed:
            yield section, key, value, ()

    def normalize_key(self, key: str) -> str:
        return key if self.format_id == "cyberpunk_user_settings_json" else key.casefold()

    def inspect(self, path: Path) -> tuple[ConfigValue, ...]:
        return self.inspect_data(path, path.read_bytes())

    def inspect_data(self, path: Path, data: bytes) -> tuple[ConfigValue, ...]:
        entries = self._entries(data.decode("utf-8-sig"))
        unique = {}
        ambiguous = set()
        for section, key, value, choices in entries:
            identity = (self.normalize_key(section), self.normalize_key(key))
            if identity in unique:
                ambiguous.add(identity)
            unique[identity] = (section, key, value, choices)
        digest = hashlib.sha256(data).hexdigest()
        rules = {
            self.normalize_key(key): rule
            for rule in self.rules if rule.writable for key in rule.keys
        }
        results: list[ConfigValue] = []
        for identity, (section, key, value, choices) in unique.items():
            if identity in ambiguous:
                continue
            rule = rules.get(self.normalize_key(key))
            if rule is None:
                continue
            if self.format_id == "cyberpunk_user_settings_json":
                if choices and rule.value_kind == "enum":
                    rule = replace(rule, values=tuple(v for v in rule.values if v in choices))
                    if value not in rule.values:
                        continue
                elif choices or rule.value_kind != "boolean":
                    continue
            if available_values(rule, value):
                results.append(ConfigValue(path, self.id, section, key, value, rule, digest))
        return tuple(results)


class UnrealConfigAdapter(ConfigAdapter):
    id = "unreal_ini"
    engine = "Unreal Engine"
    format_id = "unreal_ini"
    file_names = ("gameusersettings.ini",)

    def _entries(self, text: str):
        for section, key, value, choices in super()._entries(text):
            if section.casefold() == "scalabilitygroups" and key.casefold().startswith("sg."):
                yield section, key, value, choices


class RedEngineConfigAdapter(ConfigAdapter):
    id = "redengine_text"
    engine = "REDengine"
    format_id = "redengine_user_settings"
    file_names = ("user.settings",)


class CyberpunkConfigAdapter(ConfigAdapter):
    id = "cyberpunk_user_settings_json"
    engine = "REDengine"
    format_id = "cyberpunk_user_settings_json"
    file_names = ("usersettings.json",)

    def parse(self, text: str) -> tuple[tuple[str, str, str], ...]:
        return parse_json_options(text)

    def _entries(self, text: str):
        for option in json_options(text):
            yield option.section, option.name, option.value, option.choices


class DyingLight2ConfigAdapter(ConfigAdapter):
    id = "dl2_video_scr"
    engine = "C-Engine"
    format_id = "dl2_video_scr"
    file_names = ("video.scr",)

    def parse(self, text: str) -> tuple[tuple[str, str, str], ...]:
        return parse_dl2_assignments(text)


_ADAPTER_TYPES = {
    "unreal_ini": UnrealConfigAdapter,
    "redengine_user_settings": RedEngineConfigAdapter,
    "cyberpunk_user_settings_json": CyberpunkConfigAdapter,
    "dl2_video_scr": DyingLight2ConfigAdapter,
}


class GameSettingsAdvisor:
    def __init__(
        self,
        adapters: Iterable[ConfigAdapter] | None = None,
        *,
        knowledge: KnowledgeBase | None = None,
    ) -> None:
        self._knowledge = knowledge or load_knowledge_base()
        if adapters is not None:
            self._adapters = tuple(adapters)
            return
        built: list[ConfigAdapter] = []
        for document in self._knowledge.adapter_documents():
            adapter_type = _ADAPTER_TYPES.get(document.config_format)
            if adapter_type is None:
                continue
            rules = tuple(
                rule
                for rule in (
                    SettingRule.from_definition(item, document.config_format)
                    for item in document.settings
                )
                if rule is not None
            )
            built.append(adapter_type(document=document, rules=rules))
        self._adapters = tuple(built)

    @property
    def knowledge(self) -> KnowledgeBase:
        return self._knowledge

    @property
    def adapters(self) -> tuple[ConfigAdapter, ...]:
        return self._adapters

    def validate_change(
        self,
        adapter_id: str,
        data: bytes,
        *,
        section: str,
        key: str,
        current: str,
        proposed: str,
        setting_id: str = "",
        app_id: str = "",
        path: Path | None = None,
    ) -> None:
        if adapter_id == "redengine_user_settings":
            adapter_id = "redengine_text"
        adapters = [adapter for adapter in self.adapters if adapter.id == adapter_id]
        specific = [
            adapter for adapter in adapters
            if adapter.document and app_id in adapter.document.steam_app_ids
        ]
        for adapter in specific or adapters:
            if path and path.name.casefold() not in adapter.file_names:
                continue
            if app_id and adapter.document and adapter.document.known_game_only and not specific:
                continue
            for value in adapter.inspect_data(path or Path(), data):
                if (
                    value.section == section and value.key == key and value.value == current
                    and (not setting_id or value.rule.id == setting_id)
                    and proposed in alternative_values(value.rule, current)
                ):
                    return
        raise ValueError("The selected setting is not safely editable")

    def _select_adapter(
        self,
        game: Game,
        fingerprint: GameFingerprint,
    ) -> ConfigAdapter | None:
        scored = [
            (adapter.match(game, fingerprint), index, adapter)
            for index, adapter in enumerate(self._adapters)
            if adapter.rules
        ]
        scored = [item for item in scored if item[0] > 0]
        if not scored:
            return None
        scored.sort(key=lambda item: (-item[0], item[1]))
        return scored[0][2]

    def analyze(
        self,
        game: Game,
        fingerprint: GameFingerprint,
        measurement: PerformanceMeasurement | None,
        bottleneck: BottleneckAnalysis,
        frame_rate: FrameRateAnalysis,
        *,
        goal: str = "quality",
        target_fps: int | None = None,
        include_preferences: bool = False,
        allow_unmeasured: bool = False,
    ) -> tuple[GameSettingsAnalysis, tuple[OptimizationCandidate, ...]]:
        adapter = self._select_adapter(game, fingerprint)
        if adapter is None:
            return self._generic_analysis(game, fingerprint, bottleneck)
        files = adapter.discover(game, fingerprint)
        if not files:
            return (
                GameSettingsAnalysis(
                    "unavailable", fingerprint.engine.value, (), (),
                    "No supported existing configuration file was found.",
                    "missing_config",
                ),
                (),
            )
        values: list[ConfigValue] = []
        invalid: list[str] = []
        for path in files:
            try:
                values.extend(
                    value for value in adapter.inspect(path)
                    if value.key != "CrowdDensity" or value.section == "/gameplay/performance"
                )
            except (OSError, UnicodeError, ValueError):
                invalid.append(os.fspath(path))
        if not values:
            message = (
                "Configuration files were invalid or unsupported."
                if invalid else "No safely modifiable settings were found."
            )
            return (
                GameSettingsAnalysis(
                    "invalid" if invalid else "available",
                    fingerprint.engine.value,
                    tuple(os.fspath(path) for path in files),
                    (),
                    message,
                    "invalid_config" if invalid else "no_supported_settings",
                ),
                (),
            )

        target = settings_target_fps(fingerprint) if target_fps is None else target_fps
        findings = diagnosis_ids(bottleneck)
        recommendations = []
        measured = bool(measurement and measurement.available)
        if allow_unmeasured and not measured:
            findings = ()
        if (measured and not meets_fps_target(measurement, target)) or (allow_unmeasured and not measured):
            ranked = sorted(
                values,
                key=lambda value: (
                    next(
                        (-index for index, finding in enumerate(findings) if finding in value.rule.bottlenecks),
                        -len(findings),
                    ),
                    *recommendation_sort_key(
                        value.rule.performance_impact, value.rule.quality_impact,
                        value.rule.fps_gain_min, value.rule.fps_gain_max,
                    ),
                ),
                reverse=True,
            )
            for value in ranked:
                if not goal_allows_setting(value.rule, goal, findings, include_preferences):
                    continue
                proposed = proposed_value(value.rule, value.value)
                if proposed is not None:
                    recommendations.append(self._candidate(
                        value, proposed, fingerprint.engine.value, bottleneck.evidence,
                        automatic=True, measured=measured,
                    ))
        if recommendations:
            recommendation_state = "available"
            message = "A settings plan is available."
        elif allow_unmeasured and not measured:
            recommendation_state = "goal_no_changes"
            message = "No supported changes meet this settings goal."
        elif measurement is None or measurement.samples <= 0:
            recommendation_state = "baseline_missing"
            message = "A representative baseline is required before recommending a settings change."
        elif not measurement.available:
            recommendation_state = "baseline_unrepresentative"
            message = "The saved baseline is not representative enough for measured settings recommendations."
        elif meets_fps_target(measurement, target):
            recommendation_state = "target_met"
            message = "No changes needed"
        else:
            recommendation_state = "goal_no_changes"
            message = "No supported changes meet this settings goal."
        automatic_instances = {
            (
                candidate.files_to_modify[0],
                candidate.config_section,
                candidate.config_key,
            )
            for candidate in recommendations
            if candidate.files_to_modify
        }
        detected = tuple(
            self._detected_setting(
                value,
                automatic=(
                    os.fspath(value.path), value.section, value.key
                ) in automatic_instances,
                automatic_reason=(
                    "A settings plan is available."
                    if (
                        os.fspath(value.path), value.section, value.key
                    ) in automatic_instances
                    else message
                ),
            )
            for value in values
        )
        return (
            GameSettingsAnalysis(
                "available",
                fingerprint.engine.value,
                tuple(os.fspath(path) for path in files),
                detected,
                message,
                recommendation_state,
            ),
            tuple(recommendations),
        )

    def manual_levers(
        self, game: Game, fingerprint: GameFingerprint, *, goal: str = "performance", dlss_mod: str = "",
    ) -> tuple[DetectedGameSetting, ...]:
        """In-game changes to make by hand, with exactly one upscaler.

        The quality goal never asks to give up ray tracing or path tracing.

        ``dlss_mod`` is the DLSS-on-other-GPUs mod found in the game:
        "helixsr-scaler", "helixsr-fsr", "dlss-enabler" or "".
        """
        adapter = self._select_adapter(game, fingerprint)
        if adapter is None or adapter.document is None:
            return ()
        wanted = {"dlss_mode", "fsr_mode"}
        if goal == "performance":
            wanted |= {"path_tracing", "ray_tracing"}
        levers = {
            setting.id: self._generic_tip(SettingRule.manual_tip(setting), setting.recommended["gpu_bound"])
            for setting in adapter.document.settings
            if setting.manual and setting.id in wanted
            and setting.recommended.get("gpu_bound")
        }
        gpu = fingerprint.system.gpu
        native_dlss = bool(re.search(r"(?i)\bRTX\b", gpu))
        dlss = dlss_mod in {"helixsr-scaler", "dlss-enabler"} or (native_dlss and dlss_mod != "helixsr-fsr")
        if "dlss_mode" in levers and "fsr_mode" in levers:
            del levers["fsr_mode" if dlss else "dlss_mode"]
        elif not dlss:
            levers.pop("dlss_mode", None)
        note = {
            "helixsr-scaler": ("dlss_mode",
                               "HelixSR Scaler is installed: pick DLSS in the game and HelixSR's upscaler in its menu (Insert).",
                               "Masz HelixSR Scaler: w grze wybierz DLSS, a upscaler HelixSR w jego menu (Insert)."),
            "helixsr-fsr": ("fsr_mode",
                            "The HelixSR FSR drop-in is installed: pick AMD FSR in the game.",
                            "Masz drop-in FSR z HelixSR: w grze wybierz AMD FSR."),
            "dlss-enabler": ("dlss_mode", "DLSS Enabler is active: pick DLSS in the game.",
                             "DLSS Enabler jest aktywny: w grze wybierz DLSS."),
        }.get(dlss_mod)
        if note and note[0] in levers:
            tip = levers[note[0]]
            levers[note[0]] = replace(tip, automatic_reason=f"{tip.automatic_reason} {say(note[1], note[2])}")
        return tuple(levers.values())

    def _generic_analysis(
        self,
        game: Game,
        fingerprint: GameFingerprint,
        bottleneck: BottleneckAnalysis,
    ) -> tuple[GameSettingsAnalysis, tuple[OptimizationCandidate, ...]]:
        recommendation_keys = _recommendation_keys(bottleneck.conclusion)
        documents = self._knowledge.generic_documents(
            fingerprint.engine.value, game, fingerprint
        )
        tips: list[tuple[tuple[float, float, float, float], DetectedGameSetting]] = []
        seen: set[str] = set()
        for document in documents:
            for definition in document.settings:
                if definition.id in seen:
                    continue
                target = next(
                    (
                        definition.recommended[key]
                        for key in recommendation_keys
                        if definition.recommended.get(key)
                    ),
                    "",
                )
                if not target:
                    continue
                rule = SettingRule.manual_tip(definition)
                seen.add(definition.id)
                tips.append((
                    recommendation_sort_key(
                        rule.performance_impact,
                        rule.quality_impact,
                        rule.fps_gain_min,
                        rule.fps_gain_max,
                    ),
                    self._generic_tip(rule, target),
                ))
        tips.sort(key=lambda item: item[0], reverse=True)
        detected = tuple(item[1] for item in tips)
        return (
            GameSettingsAnalysis(
                "generic",
                fingerprint.engine.value,
                (),
                detected,
                say(
                    "Automatic reading of settings files is not available for this game. "
                    "These general tips must be changed manually in the game menu.",
                    "Automatyczny odczyt plików ustawień jest niedostępny dla tej gry. "
                    "Skorzystaj z ogólnych wskazówek, aby zmienić ustawienia w menu gry.",
                ),
                "generic",
            ),
            (),
        )

    @staticmethod
    def _generic_tip(rule: SettingRule, target: str) -> DetectedGameSetting:
        label = rule.display_label
        target = say("Off" if target == "false" else target, _POLISH_TIP_VALUES.get(target, target))
        reason = say(
            f"Change {label} to {target} in the game menu.",
            f"W menu gry ustaw opcję „{label}” na „{target}”.",
        )
        description = rule.display_quality_description
        if description:
            reason = f"{reason} {description}"
        return DetectedGameSetting(
            id=rule.id,
            label=label,
            category=rule.display_category,
            file="",
            section="",
            key="",
            value="",
            adapter="generic",
            modifiable=False,
            instance_id=f"generic:{rule.id}",
            available_values=(target,),
            alternative_values=(),
            suggested_value=target,
            performance_impact=rule.performance_impact,
            quality_impact=rule.quality_impact,
            confidence_label=rule.confidence,
            estimated_fps_gain=_estimated_gain(rule),
            visual_cost=_visual_cost(rule),
            automatically_recommended=False,
            automatic_reason=reason,
            config_sha256="",
        )

    def manual_candidate(
        self,
        settings: GameSettingsAnalysis,
        instance_id: str,
        proposed: str,
    ) -> OptimizationCandidate:
        setting = next(
            (item for item in settings.detected if item.instance_id == instance_id),
            None,
        )
        if setting is None or not setting.modifiable:
            raise ValueError("The selected setting is not safely editable")
        if not any(
            rule.writable and rule.id == setting.id
            and adapter.normalize_key(setting.key) == adapter.normalize_key(key)
            and proposed in alternative_values(rule, setting.value)
            for adapter in self.adapters if adapter.id == setting.adapter
            for rule in adapter.rules
            for key in rule.keys
        ):
            raise ValueError("The selected setting is not safely editable")
        if proposed not in setting.alternative_values:
            raise ValueError("The selected value is not supported for this setting")
        evidence = (
            f"{setting.key} is present in {Path(setting.file).name}",
            setting.automatic_reason,
        )
        return OptimizationCandidate(
            id=f"manual_setting:{setting.instance_id}:{proposed}",
            target=setting.category,
            mechanism=f"Existing {setting.label} setting",
            source=f"{settings.engine} configuration and manual user-directed test",
            evidence=evidence,
            current_value=setting.value,
            proposed_value=proposed,
            expected_effect=(
                "Test the effect of this supported existing setting; the actual "
                "result must be measured"
            ),
            quality_impact=setting.quality_impact,
            risk="Low; one existing text setting is changed and backed up",
            reversible=True,
            requires_measurement=True,
            engine_support=settings.engine,
            api_support="Uses an existing game configuration value",
            files_to_modify=(setting.file,),
            automatically_selected=False,
            setting_id=setting.id,
            setting_label=setting.label,
            setting_category=setting.category,
            performance_impact=setting.performance_impact,
            confidence_label=setting.confidence_label,
            estimated_fps_gain=setting.estimated_fps_gain,
            visual_cost=setting.visual_cost,
            config_sha256=setting.config_sha256,
            config_section=setting.section,
            config_key=setting.key,
            config_adapter=setting.adapter,
        )

    @staticmethod
    def _candidate(
        value: ConfigValue,
        proposed: str,
        engine: str,
        evidence: tuple[str, ...],
        *,
        automatic: bool,
        measured: bool = True,
    ) -> OptimizationCandidate:
        if not value.rule.writable or proposed not in alternative_values(value.rule, value.value):
            raise ValueError("The selected setting is not safely editable")
        instance = setting_instance_id(value)
        return OptimizationCandidate(
            id=f"game_setting:{instance}:{proposed}",
            target=value.rule.display_category,
            mechanism=f"Existing {value.rule.display_label} setting",
            source=f"{engine} configuration and representative baseline" if measured else f"{engine} configuration",
            evidence=evidence,
            current_value=value.value,
            proposed_value=proposed,
            expected_effect=PREFERENCE_EFFECT if is_visual_preference(value.rule) else (
                "Reduce the workload associated with this existing setting; "
                "the actual effect must be measured"
            ),
            quality_impact=value.rule.quality_impact,
            risk="Low; one existing text setting is changed and backed up",
            reversible=True,
            requires_measurement=measured,
            engine_support=engine,
            api_support="Uses an existing game configuration value",
            files_to_modify=(os.fspath(value.path),),
            automatically_selected=automatic,
            setting_id=value.rule.id,
            setting_label=value.rule.display_label,
            setting_category=value.rule.display_category,
            performance_impact=value.rule.performance_impact,
            confidence_label=value.rule.confidence,
            estimated_fps_gain="" if is_visual_preference(value.rule) else _estimated_gain(value.rule),
            visual_cost=_visual_cost(value.rule),
            config_sha256=value.sha256,
            config_section=value.section,
            config_key=value.key,
            config_adapter=value.adapter,
        )

    @staticmethod
    def _detected_setting(
        value: ConfigValue,
        *,
        automatic: bool,
        automatic_reason: str,
    ) -> DetectedGameSetting:
        available = available_values(value.rule, value.value)
        alternatives = alternative_values(value.rule, value.value)
        return DetectedGameSetting(
            value.rule.id,
            value.rule.display_label,
            value.rule.display_category,
            os.fspath(value.path),
            value.section,
            value.key,
            value.value,
            value.adapter,
            bool(alternatives),
            setting_instance_id(value),
            available,
            alternatives,
            alternatives[0] if alternatives else "",
            value.rule.performance_impact,
            value.rule.quality_impact,
            value.rule.confidence,
            _estimated_gain(value.rule),
            _visual_cost(value.rule),
            automatic,
            automatic_reason,
            value.sha256,
        )


def settings_target_fps(fingerprint: GameFingerprint) -> int:
    refresh = fingerprint.system.refresh_rate or 0
    return round(refresh) if math.isfinite(refresh) and refresh > 0 else 0


def meets_fps_target(measurement: PerformanceMeasurement, target: int) -> bool:
    """The average reaches the target and the 1% low shows no pacing problem.

    A 2% tolerance covers caps and refresh rates such as 59.94 Hz. Requiring the
    1% low itself to reach the target would never pass for a capped game.
    """
    return target > 0 and (
        (measurement.average_fps or 0) >= target * 0.98
        and (measurement.one_percent_low_fps or 0) >= target * 0.70
    )


def diagnosis_ids(bottleneck: BottleneckAnalysis) -> tuple[str, ...]:
    return tuple(dict.fromkeys((
        bottleneck.conclusion,
        *(finding.id for finding in bottleneck.findings),
    )))


PREFERENCE_EFFECT = "Turns off a visual effect because you asked to; do not expect a higher frame rate"


def is_visual_preference(rule: SettingRule) -> bool:
    return rule.category.casefold() == "visual preference" or rule.id.endswith((
        "motion_blur", "motionblur", "film_grain", "vignette", "chromatic_aberration",
        "lens_flare", "lens_flares", "depth_of_field", "dof",
    ))


def goal_allows_setting(
    rule: SettingRule, goal: str, findings: tuple[str, ...], include_preferences: bool = False,
) -> bool:
    preference = is_visual_preference(rule)
    if preference:
        # A matter of taste, not of FPS: the opt-in alone decides.
        return include_preferences
    if (
        rule.bottlenecks == ("cpu_bottleneck",)
        or rule.id in {"crowd_density", "lod_preset"}
        or rule.category.casefold() == "cpu"
    ) and "cpu_bottleneck" not in findings:
        return False
    if rule.id.endswith("texture_quality") and "vram_pressure" not in findings:
        return False
    gain = rank_weight(rule.performance_impact)
    cost = quality_weight(rule.quality_impact)
    if gain >= rank_weight("high") and cost <= quality_weight("low"):
        return True
    return goal == "performance" and (
        (gain >= rank_weight("medium") and cost <= quality_weight("medium"))
        or (gain >= rank_weight("very_high") and cost == quality_weight("high"))
    )


def suggested_fps_cap(
    measurement: PerformanceMeasurement | None, bottleneck: BottleneckAnalysis,
) -> int:
    if measurement is None or not measurement.available or bottleneck.conclusion != "cpu_bottleneck":
        return 0
    sustainable = measurement.one_percent_low_fps or 0
    if measurement.p95_frametime_ms and measurement.p95_frametime_ms > 0:
        p5_fps = 1000 / measurement.p95_frametime_ms
        sustainable = min(sustainable, p5_fps) if sustainable else p5_fps
    if not math.isfinite(sustainable) or sustainable < 2:
        return 0
    limit = math.floor(sustainable * 0.97)
    common = (240, 200, 180, 165, 144, 120, 100, 90, 75, 72, 60, 50, 48, 45, 40, 36, 30)
    return next((fps for fps in common if limit - 8 <= fps <= limit), limit)


def _recommendation_keys(conclusion: str) -> tuple[str, ...]:
    if conclusion == "gpu_bottleneck":
        return ("gpu_bound",)
    if conclusion == "cpu_bottleneck":
        return ("cpu_bound",)
    if conclusion == "vram_pressure":
        return ("vram_limited",)
    if conclusion == "ram_pressure":
        return ("vram_limited", "ram_limited")
    return ("gpu_bound", "cpu_bound", "vram_limited", "ram_limited")


def _estimated_gain(rule: SettingRule) -> str:
    estimate = say(rule.performance_estimate, rule.performance_estimate_pl or rule.performance_estimate)
    if estimate:
        return estimate
    level = rule.performance_impact.replace("_", " ").capitalize()
    level_pl = _POLISH_GAIN_LEVELS.get(rule.performance_impact, level)
    return say(
        f"{level} potential gain; no reliable FPS percentage",
        f"{level_pl} potencjalny wzrost FPS. Brak wiarygodnej wartości procentowej.",
    )


def _visual_cost(rule: SettingRule) -> str:
    level = rule.quality_impact.replace("_", " ").capitalize()
    level_pl = _POLISH_QUALITY_LEVELS.get(rule.quality_impact, level)
    description = rule.display_quality_description
    if description:
        return say(f"{level}: {description}", f"{level_pl} – {description}")
    return say(level, level_pl)


def parse_assignments(text: str) -> tuple[tuple[str, str, str], ...]:
    section = ""
    values: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        section_match = _SECTION.match(line)
        if section_match:
            section = section_match.group(1).strip()
            continue
        match = _ASSIGNMENT.match(line)
        if match:
            values.append((section, match.group("key").strip(), match.group("value").strip()))
    return tuple(values)


def proposed_value(rule: SettingRule, current: str) -> str | None:
    alternatives = alternative_values(rule, current)
    return alternatives[0] if alternatives else None


def available_values(rule: SettingRule, current: str) -> tuple[str, ...]:
    if not rule.writable:
        return ()
    value = current.strip()
    values = rule.values
    if rule.value_kind == "scalability" and not values:
        values = ("0", "1", "2", "3", "4")
    if rule.value_kind not in {"boolean", "enum", "integer", "scalability", "float"} or not values:
        return ()
    for index, candidate in enumerate(values):
        if candidate == value:
            return tuple(reversed(values[: index + 1]))
    for index, candidate in enumerate(values):
        if candidate.casefold() == value.casefold():
            return tuple(reversed(values[: index + 1]))
    return ()


def alternative_values(rule: SettingRule, current: str) -> tuple[str, ...]:
    values = available_values(rule, current)
    return values[1:] if len(values) > 1 else ()


def setting_instance_id(value: ConfigValue) -> str:
    identity = "\0".join(
        (os.fspath(value.path), value.section.casefold(), value.key.casefold())
    )
    return f"{value.rule.id}:{hashlib.sha256(identity.encode()).hexdigest()[:16]}"


def replace_existing_setting(
    data: bytes,
    *,
    section: str,
    key: str,
    current: str,
    proposed: str,
) -> bytes:
    has_bom = data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    active_section = ""
    found = 0
    output: list[str] = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        section_match = _SECTION.match(body)
        if section_match:
            active_section = section_match.group(1).strip()
            output.append(line)
            continue
        match = _ASSIGNMENT.match(body)
        if (
            match
            and active_section.casefold() == section.casefold()
            and match.group("key").strip().casefold() == key.casefold()
        ):
            if match.group("value").strip() != current:
                raise RuntimeError("The config changed after analysis")
            found += 1
            output.append(
                match.group("prefix") + proposed + match.group("suffix") + ending
            )
        else:
            output.append(line)
    if found != 1:
        raise RuntimeError("The supported config setting is missing or duplicated")
    updated_text = "".join(output)
    updated = updated_text.encode("utf-8")
    if has_bom:
        updated = b"\xef\xbb\xbf" + updated
    matches = [
        value for value in parse_assignments(updated_text)
        if value[0].casefold() == section.casefold()
        and value[1].casefold() == key.casefold()
    ]
    if len(matches) != 1 or matches[0][2] != proposed:
        raise RuntimeError("The modified configuration did not validate")
    return updated


def proton_user_roots(game: Game) -> tuple[Path, ...]:
    app_id = str(game.steam_app_id or "")
    if not app_id:
        return ()
    try:
        root = game.install_path.resolve(strict=True)
    except OSError:
        return ()
    for parent in (root, *root.parents):
        if parent.name.casefold() != "steamapps":
            continue
        users = parent / "compatdata" / app_id / "pfx" / "drive_c" / "users"
        return (users,) if users.is_dir() else ()
    return ()


def allowed_config_roots(game: Game) -> tuple[Path, ...]:
    roots: list[Path] = []
    try:
        roots.append(game.install_path.resolve(strict=True))
    except OSError:
        pass
    roots.extend(path.resolve() for path in proton_user_roots(game))
    return tuple(roots)


def is_allowed_config_path(game: Game, path: Path) -> bool:
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    for root in allowed_config_roots(game):
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def read_config_setting(
    adapter: str,
    path: Path,
    *,
    section: str,
    key: str,
) -> str | None:
    try:
        return read_setting_for_adapter(
            adapter, path.read_bytes(), section=section, key=key
        )
    except OSError:
        return None


__all__ = [
    "ConfigAdapter",
    "ConfigValue",
    "CyberpunkConfigAdapter",
    "DyingLight2ConfigAdapter",
    "GameSettingsAdvisor",
    "RedEngineConfigAdapter",
    "SettingRule",
    "UnrealConfigAdapter",
    "available_values",
    "is_allowed_config_path",
    "parse_assignments",
    "proposed_value",
    "read_config_setting",
    "replace_existing_setting",
    "replace_setting_for_adapter",
]
