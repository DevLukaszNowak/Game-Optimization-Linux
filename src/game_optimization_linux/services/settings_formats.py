from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Iterator


_JSON_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_MAX_JSON_DEPTH = 100
_DL2_LINE = re.compile(
    r"^(?P<prefix>\s*(?P<key>[A-Za-z0-9_][A-Za-z0-9_ ]*?)\s*\(\s*)"
    r"(?P<value>.*?)"
    r"(?P<suffix>\s*\)\s*(?://[^\r\n]*)?)$"
)


@dataclass(frozen=True, slots=True)
class _JsonNode:
    kind: str
    start: int
    end: int
    value: Any = None
    pairs: tuple[tuple[str, "_JsonNode", "_JsonNode"], ...] = ()
    items: tuple["_JsonNode", ...] = ()


class _JsonParser:
    """Small JSON parser that keeps source spans for lossless edits."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.length = len(text)
        self.position = 0

    def parse(self) -> _JsonNode:
        node = self._value(0)
        self._skip()
        if self.position != self.length:
            raise ValueError("Unexpected data after JSON document")
        return node

    def _skip(self) -> None:
        while self.position < self.length and self.text[self.position] in " \t\r\n":
            self.position += 1

    def _value(self, depth: int) -> _JsonNode:
        self._skip()
        if self.position >= self.length:
            raise ValueError("Unexpected end of JSON")
        char = self.text[self.position]
        if char in "{[" and depth >= _MAX_JSON_DEPTH:
            raise ValueError("JSON nesting exceeds the supported depth")
        if char == "{":
            return self._object(depth + 1)
        if char == "[":
            return self._array(depth + 1)
        if char == '"':
            start = self.position
            raw = self._string_token()
            return _JsonNode("string", start, self.position, json.loads(raw))
        if char == "-" or char.isdigit():
            start = self.position
            match = _JSON_NUMBER.match(self.text, self.position)
            if match is None:
                raise ValueError("Invalid JSON number")
            self.position = match.end()
            return _JsonNode("number", start, self.position, match.group(0))
        for literal in ("true", "false", "null"):
            if self.text.startswith(literal, self.position):
                start = self.position
                self.position += len(literal)
                return _JsonNode("literal", start, self.position, literal)
        raise ValueError(f"Unexpected JSON character at {self.position}")

    def _string_token(self) -> str:
        if self.position >= self.length or self.text[self.position] != '"':
            raise ValueError("Expected JSON string")
        start = self.position
        self.position += 1
        while self.position < self.length:
            char = self.text[self.position]
            if char == "\\":
                self.position += 2
                continue
            self.position += 1
            if char == '"':
                return self.text[start:self.position]
        raise ValueError("Unterminated JSON string")

    def _object(self, depth: int) -> _JsonNode:
        start = self.position
        self.position += 1
        pairs: list[tuple[str, _JsonNode, _JsonNode]] = []
        self._skip()
        if self._consume("}"):
            return _JsonNode("object", start, self.position, pairs=tuple(pairs))
        while True:
            self._skip()
            key_start = self.position
            raw = self._string_token()
            key = json.loads(raw)
            key_node = _JsonNode("key", key_start, self.position, key)
            self._skip()
            if not self._consume(":"):
                raise ValueError("Expected ':' in JSON object")
            value = self._value(depth)
            pairs.append((key, key_node, value))
            self._skip()
            if self._consume("}"):
                break
            if not self._consume(","):
                raise ValueError("Expected ',' in JSON object")
        return _JsonNode("object", start, self.position, pairs=tuple(pairs))

    def _array(self, depth: int) -> _JsonNode:
        start = self.position
        self.position += 1
        items: list[_JsonNode] = []
        self._skip()
        if self._consume("]"):
            return _JsonNode("array", start, self.position, items=tuple(items))
        while True:
            items.append(self._value(depth))
            self._skip()
            if self._consume("]"):
                break
            if not self._consume(","):
                raise ValueError("Expected ',' in JSON array")
        return _JsonNode("array", start, self.position, items=tuple(items))

    def _consume(self, token: str) -> bool:
        if self.text.startswith(token, self.position):
            self.position += len(token)
            return True
        return False


@dataclass(frozen=True, slots=True)
class JsonOption:
    section: str
    name: str
    value: str
    value_node: _JsonNode
    index_node: _JsonNode | None = None
    choices: tuple[str, ...] = ()


def _json_option(section: str, name: str, node: _JsonNode) -> JsonOption | None:
    values = _pairs(node, "value")
    types = _pairs(node, "type")
    dynamic = _pairs(node, "is_dynamic")
    if len(values) != 1 or len(types) != 1 or types[0].kind != "string":
        return None
    if dynamic and (len(dynamic) != 1 or dynamic[0].kind != "literal" or dynamic[0].value != "false"):
        return None
    value = values[0]
    indices = _pairs(node, "index")
    lists = _pairs(node, "values") + _pairs(node, "listItems")
    if types[0].value == "bool":
        if indices or lists or value.kind != "literal" or value.value not in {"true", "false"}:
            return None
        return JsonOption(section, name, value.value, value)
    list_types = {"string_list", "name_list"} if name == "CrowdDensity" else {"string_list"}
    if types[0].value not in list_types or value.kind != "string":
        return None
    if len(indices) != 1 or indices[0].kind != "number" or len(lists) != 1:
        return None
    if lists[0].kind != "array" or any(item.kind != "string" for item in lists[0].items):
        return None
    choices = tuple(item.value for item in lists[0].items)
    if len(set(choices)) != len(choices) or value.value not in choices:
        return None
    if indices[0].value != str(choices.index(value.value)):
        return None
    return JsonOption(section, name, value.value, value, indices[0], choices)


def _option_nodes(text: str) -> Iterator[tuple[str, str, _JsonNode]]:
    root = _JsonParser(text).parse()
    groups = _pairs(root, "data")
    if len(groups) != 1 or groups[0].kind != "array":
        raise ValueError("Missing Cyberpunk settings data")
    for group in groups[0].items:
        sections = _pairs(group, "group_name")
        options = _pairs(group, "options")
        if len(sections) != 1 or sections[0].kind != "string" or not sections[0].value:
            continue
        if len(options) != 1 or options[0].kind != "array":
            continue
        for node in options[0].items:
            names = _pairs(node, "name")
            if len(names) != 1 or names[0].kind != "string":
                continue
            yield sections[0].value, names[0].value, node


def _crowd_density_options(nodes: list[tuple[str, _JsonNode]]) -> tuple[JsonOption, ...]:
    if len(nodes) != 2 or {section for section, _ in nodes} != {
        "/gameplay/performance", "/graphics/performance",
    }:
        return ()
    options = [_json_option(section, "CrowdDensity", node) for section, node in nodes]
    if any(option is None or option.index_node is None for option in options):
        return ()
    if len({option.value for option in options}) != 1:
        return ()
    choices = tuple(
        choice for choice in options[0].choices
        if all(choice in option.choices for option in options)
    )
    return tuple(
        JsonOption(option.section, option.name, option.value, option.value_node, option.index_node, choices)
        for option in options
    )


def json_options(text: str) -> tuple[JsonOption, ...]:
    unique: dict[str, JsonOption | None] = {}
    crowd_density = []
    for section, name, node in _option_nodes(text):
        if name == "CrowdDensity":
            crowd_density.append((section, node))
        else:
            unique[name] = None if name in unique else _json_option(section, name, node)
    options = tuple(option for option in unique.values() if option is not None)
    return options + _crowd_density_options(crowd_density)


def parse_json_options(text: str) -> tuple[tuple[str, str, str], ...]:
    return tuple((item.section, item.name, item.value) for item in json_options(text))


def read_json_option(data: bytes, key: str, section: str = "") -> str | None:
    matches = [
        node for group, name, node in _option_nodes(_decode_json(data))
        if name == key and (not section or group == section)
    ]
    if len(matches) != 1:
        return None
    values = _pairs(matches[0], "value")
    if len(values) != 1 or values[0].kind not in {"string", "number", "literal"}:
        return None
    return values[0].value


def replace_json_option(
    data: bytes,
    *,
    section: str,
    key: str,
    current: str,
    proposed: str,
) -> bytes:
    text = _decode_json(data)
    option = next((
        item for item in json_options(text) if item.name == key and item.section == section
    ), None)
    if option is None or option.value != current:
        raise RuntimeError("The config setting is missing, ambiguous or changed")
    if key == "CrowdDensity":
        if proposed not in option.choices:
            raise RuntimeError("The proposed value is not supported by both Crowd Density options")
        edits = []
        for group, name, node in _option_nodes(text):
            if name == key:
                edits.extend(_json_option_edits(_json_option(group, name, node), proposed))
        updated = _apply_edits(text, edits)
        if sum(name == key and value == proposed for _, name, value in parse_json_options(updated)) != 2:
            raise RuntimeError("The modified configuration did not validate")
    else:
        updated = _apply_edits(text, _json_option_edits(option, proposed))
        if (section, key, proposed) not in parse_json_options(updated):
            raise RuntimeError("The modified configuration did not validate")
    return _encode_json(updated, data)


def _json_option_edits(option: JsonOption, proposed: str) -> list[tuple[int, int, str]]:
    value = option.value_node
    if option.index_node is None:
        if proposed not in {"true", "false"}:
            raise RuntimeError("The proposed value is not boolean")
        return [(value.start, value.end, proposed)]
    else:
        if proposed not in option.choices:
            raise RuntimeError("The proposed value is not supported by this option")
        index = option.index_node
        return [
            (value.start, value.end, json.dumps(proposed, ensure_ascii=False)),
            (index.start, index.end, str(option.choices.index(proposed))),
        ]


def parse_dl2_assignments(text: str) -> tuple[tuple[str, str, str], ...]:
    values: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        match = _DL2_LINE.match(line)
        if match:
            values.append(
                ("", match.group("key").strip(), _unquote(match.group("value").strip()))
            )
    return tuple(values)


def read_dl2_setting(data: bytes, key: str) -> str | None:
    text = data.decode("utf-8-sig")
    matches = [
        value
        for _section, name, value in parse_dl2_assignments(text)
        if name.casefold() == key.casefold()
    ]
    return matches[0] if len(matches) == 1 else None


def replace_dl2_setting(
    data: bytes,
    *,
    key: str,
    current: str,
    proposed: str,
) -> bytes:
    has_bom = data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    output: list[str] = []
    found = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        match = _DL2_LINE.match(body)
        if match and match.group("key").strip().casefold() == key.casefold():
            if _unquote(match.group("value").strip()) != current:
                raise RuntimeError("The config changed after analysis")
            found += 1
            raw_value = match.group("value")
            replacement = (
                f'"{proposed}"' if raw_value.strip().startswith('"') else proposed
            )
            start, end = match.span("value")
            body = body[:start] + replacement + body[end:]
        output.append(body + ending)
    if found != 1:
        raise RuntimeError("The supported config setting is missing or duplicated")
    updated_text = "".join(output)
    updated = updated_text.encode("utf-8")
    if has_bom:
        updated = b"\xef\xbb\xbf" + updated
    values = [
        value
        for _section, name, value in parse_dl2_assignments(updated_text)
        if name.casefold() == key.casefold()
    ]
    if len(values) != 1 or values[0] != proposed:
        raise RuntimeError("The modified configuration did not validate")
    return updated


def replace_setting_for_adapter(
    adapter: str,
    data: bytes,
    *,
    section: str,
    key: str,
    current: str,
    proposed: str,
    setting_id: str = "",
    app_id: str = "",
    path: Path | None = None,
) -> bytes:
    from .game_settings import GameSettingsAdvisor, replace_existing_setting

    GameSettingsAdvisor().validate_change(
        adapter, data, section=section, key=key, current=current, proposed=proposed,
        setting_id=setting_id, app_id=app_id, path=path,
    )
    if adapter in {"unreal_ini", "redengine_user_settings", "redengine_text"}:
        return replace_existing_setting(
            data,
            section=section,
            key=key,
            current=current,
            proposed=proposed,
        )
    if adapter == "cyberpunk_user_settings_json":
        return replace_json_option(
            data, section=section, key=key, current=current, proposed=proposed
        )
    if adapter == "dl2_video_scr":
        return replace_dl2_setting(
            data, key=key, current=current, proposed=proposed
        )
    raise ValueError("Unsupported configuration adapter")


def read_setting_for_adapter(
    adapter: str,
    data: bytes,
    *,
    section: str,
    key: str,
) -> str | None:
    if adapter in {"unreal_ini", "redengine_user_settings", "redengine_text"}:
        from .game_settings import parse_assignments

        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            return None
        matches = [
            value
            for found_section, found_key, value in parse_assignments(text)
            if found_section.casefold() == section.casefold()
            and found_key.casefold() == key.casefold()
        ]
        return matches[0] if len(matches) == 1 else None
    if adapter == "cyberpunk_user_settings_json":
        try:
            return read_json_option(data, key, section)
        except (OSError, UnicodeError, ValueError):
            return None
    if adapter == "dl2_video_scr":
        try:
            return read_dl2_setting(data, key)
        except (OSError, UnicodeError, ValueError):
            return None
    return None


def _pairs(node: _JsonNode, key: str) -> list[_JsonNode]:
    return [value for name, _key_node, value in node.pairs if name == key]


def _apply_edits(text: str, edits: list[tuple[int, int, str]]) -> str:
    occupied: set[tuple[int, int]] = set()
    for start, end, _replacement in edits:
        if (start, end) in occupied:
            raise RuntimeError("The config value is ambiguous")
        occupied.add((start, end))
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _decode_json(data: bytes) -> str:
    return data.decode("utf-8-sig")


def _encode_json(text: str, original: bytes) -> bytes:
    encoded = text.encode("utf-8")
    if original.startswith(b"\xef\xbb\xbf"):
        encoded = b"\xef\xbb\xbf" + encoded
    return encoded


__all__ = [
    "json_options",
    "parse_dl2_assignments",
    "parse_json_options",
    "read_dl2_setting",
    "read_json_option",
    "read_setting_for_adapter",
    "replace_dl2_setting",
    "replace_json_option",
    "replace_setting_for_adapter",
]