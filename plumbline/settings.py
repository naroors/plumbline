"""User settings for AI wording: the OpenRouter key and the model list, saved in settings.json.

settings.json sits next to server.py (never under web/, which is served to the browser) and is
gitignored. Saved values win; OPENROUTER_API_KEY / PLUMBLINE_MODEL from the environment or .env
are the fallback, so the CLI keeps working without the web app.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "settings.json"
DEFAULT_MODEL = "meta/muse-ember-1.1:free"
MODEL_RE = re.compile(r"[A-Za-z0-9._:/@+\-]{1,120}")
KEY_RE = re.compile(r"[\x21-\x7e]{8,300}")   # printable ASCII, no spaces
MAX_MODELS = 30
_lock = threading.Lock()


class SettingsError(ValueError):
    """A user-facing problem; `key` and `kw` pick the message in plumbline/i18n.py."""
    def __init__(self, key: str, **kw):
        super().__init__(key)
        self.key, self.kw = key, kw


def load() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    tmp = PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, PATH)


def api_key() -> str | None:
    return load().get("api_key") or os.environ.get("OPENROUTER_API_KEY") or None


def key_source() -> str | None:
    if load().get("api_key"):
        return "settings"
    return "env" if os.environ.get("OPENROUTER_API_KEY") else None


def model() -> str:
    return load().get("model") or os.environ.get("PLUMBLINE_MODEL") or DEFAULT_MODEL


def models() -> list[str]:
    saved = [m for m in load().get("models", []) if isinstance(m, str) and MODEL_RE.fullmatch(m)]
    current = model()
    return saved if current in saved else [current, *saved]


def public() -> dict:
    """What the browser may see: never the key itself, only whether one is set and its last 4 characters."""
    key = api_key()
    return dict(has_key=bool(key), key_hint=key[-4:] if key else None, key_source=key_source(),
                model=model(), models=models(), default_model=DEFAULT_MODEL)


def update(api_key_new: str | None = None, clear_key: bool = False,
           models_new: list[str] | None = None, model_new: str | None = None) -> dict:
    """Validate and save. Raises SettingsError."""
    with _lock:
        data = load()
        if clear_key:
            data.pop("api_key", None)
        if api_key_new is not None:
            k = api_key_new.strip()
            if not KEY_RE.fullmatch(k):
                raise SettingsError("bad_key")
            data["api_key"] = k
        if models_new is not None:
            clean: list[str] = []
            for m in models_new:
                m = str(m).strip()
                if not MODEL_RE.fullmatch(m):
                    raise SettingsError("bad_model", m=m[:60])
                if m not in clean:
                    clean.append(m)
            if len(clean) > MAX_MODELS:
                raise SettingsError("too_many_models", n=MAX_MODELS)
            data["models"] = clean
        if model_new is not None:
            m = model_new.strip()
            if not MODEL_RE.fullmatch(m):
                raise SettingsError("bad_model", m=m[:60])
            data["model"] = m
            if m not in data.setdefault("models", []):
                data["models"].append(m)
        elif models_new is not None and data.get("model") and data["model"] not in data["models"]:
            data.pop("model", None)   # the selected model was removed: fall back to the default
        _write(data)
    return public()
