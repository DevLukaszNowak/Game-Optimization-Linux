"""Validated profile directory names."""

import re

_APP_ID_PATTERN = re.compile(r"^[1-9][0-9]*$")
_LOCAL_GAME_ID_PATTERN = re.compile(r"^local-[0-9a-f]{24}$")
# Ids built by the Heroic/Lutris providers; used as file names, so no dots-only parts.
_LAUNCHER_GAME_ID_PATTERN = re.compile(r"^(?:heroic|lutris)-[A-Za-z0-9][A-Za-z0-9._%-]{0,119}$")


def validate_app_id(value: object) -> str:
    app_id = str(value or "").strip()
    if not _APP_ID_PATTERN.fullmatch(app_id):
        raise ValueError("app_id must be a positive decimal Steam AppID")
    return app_id


def validate_game_key(value: object) -> str:
    game_key = str(value or "").strip()
    if (
        _APP_ID_PATTERN.fullmatch(game_key)
        or _LOCAL_GAME_ID_PATTERN.fullmatch(game_key)
        or (_LAUNCHER_GAME_ID_PATTERN.fullmatch(game_key) and ".." not in game_key)
    ):
        return game_key
    raise ValueError("game key must be a Steam AppID or a stable local, Heroic or Lutris game ID")
