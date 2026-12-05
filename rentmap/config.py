import json
import os
from pathlib import Path


def home() -> Path:
    p = Path(os.environ.get("RENTMAP_HOME") or Path.home() / ".rentmap")
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return home() / "rentmap.db"


def profile_dir() -> Path:
    return home() / "browser-profile"


PARSER_VERSION = 3

DEFAULT_SETTINGS = {
    "city": "",
    "country_code": "",
    "languages": "auto",
    "parser": "rules",
    "llm_provider": "ollama",
    "llm_model": "",
    "llm_base_url": "",
    "llm_api_key": "",
    "headless": False,
    "browser_channel": "",
    "cdp_url": "",
    "ui_locale": "en-US",
    "max_posts_per_group": 150,
    "scroll_pause_min": 1.5,
    "scroll_pause_max": 3.5,
    "group_pause_min": 5.0,
    "group_pause_max": 12.0,
    "old_streak_stop": 4,
    "fb_logged_in": False,
    "city_center": None,
    "city_bbox": None,
}

SECRET_KEYS = {"llm_api_key"}


def public_settings(s: dict) -> dict:
    """Settings for the UI: secrets are never returned, only whether they are set."""
    from .parsers.lexicon import country_info, currency_limits, resolve_languages
    out = {k: v for k, v in s.items() if k not in SECRET_KEYS}
    _, curs = country_info(s.get("country_code"))
    out["detected"] = {"languages": resolve_languages(s.get("country_code"), s.get("languages")),
                       "currency": (curs or ["EUR"])[0], "limits": currency_limits((curs or ["EUR"])[0])}
    for k in SECRET_KEYS:
        out[k + "_set"] = bool(s.get(k))
    return out


def dumps(v) -> str:
    return json.dumps(v, ensure_ascii=False)
