"""Languages for server-made text: error messages, template feedback and the video overlay.

English is the default and the fallback for any missing string. To add a language: a block in
MESSAGES, a plural rule in plural(), an entry in COUNTRY_LANG, a block in web/i18n.js and a
block under each check's `i18n:` in exercises/*.yaml.
"""
from __future__ import annotations

LANGS = ("en", "pl")
DEFAULT = "en"
# Countries whose residents most likely want a language other than English. Used only to ask.
COUNTRY_LANG = {"PL": "pl"}


def norm(lang: str | None) -> str:
    return lang if lang in LANGS else DEFAULT


def plural(lang: str, n: int) -> str:
    """CLDR plural category: 'one', 'few' or 'many'/'other'."""
    if lang == "pl":
        if n == 1:
            return "one"
        if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
            return "few"
        return "many"
    return "one" if n == 1 else "other"


UNITS = {
    "en": {"rep": {"one": "rep", "other": "reps"}, "segment": {"one": "segment", "other": "segments"},
           "clip": {"one": "clip", "other": "clips"}},
    "pl": {"rep": {"one": "powtórzenie", "few": "powtórzenia", "many": "powtórzeń"},
           "segment": {"one": "część", "few": "części", "many": "części"},
           "clip": {"one": "klip", "few": "klipy", "many": "klipów"}},
}


def unit(lang: str, name: str, n: int) -> str:
    forms = UNITS[norm(lang)].get(name) or UNITS["en"].get(name) or {"one": name, "other": name + "s"}
    cat = plural(norm(lang), n)
    return forms.get(cat) or forms.get("many") or forms.get("other") or name


def unit_list(lang: str, name: str, n: int) -> str:
    """Unit before a list of numbers ("reps 1, 2, 5" / "powtórzenia 1, 2, 5"): a count's forms don't fit here."""
    return unit(lang, name, 1 if n == 1 else 2)


MESSAGES = {
    "en": {
        # server errors
        "bad_type": "Unsupported file type '{ext}'. Use MP4, MOV or WebM.",
        "bad_lift": "Unknown exercise '{lift}'.",
        "bad_crop": "Area must be whole, left or right.",
        "too_big": "Video is larger than {mb} MB.",
        "bad_key": "That key doesn't look right: 8–300 characters, no spaces.",
        "bad_model": "'{m}' isn't a valid model ID (like openai/gpt-4o-mini).",
        "too_many_models": "Keep it to {n} models or fewer.",
        # template feedback
        "fb_unjudged": ("I couldn't judge this video: I never saw a clear view of a full rep. "
                        "Follow the filming tips for this lift: steady phone, the whole movement in frame, nothing in the way."),
        "fb_all_pass": "All measured checks passed on {n} {unit}. Keep filming your sets so we can track drift over time.",
        "fb_main": "Main issue: {fault} (seen in {unit} {where} of {total}).",
        "fb_also": "Also: {fault} ({unit} {where}).",
        "fb_next": "Next set: {cue}",
        # video overlay
        "ov_hip": "Hip", "ov_knee": "Knee", "ov_elbow": "Elbow",
        "ov_rep": "Rep {i} of {n}", "ov_part": "Part {i} of {n}",
        "ov_tempo": "down {d:.1f}s · up {u:.1f}s",
        "ov_fix": "Fix: {what}", "ov_rep_good": "Rep looks good", "ov_between": "Between reps",
        "ov_good": "Looks good", "ov_cant": "Can't judge: no clear rep seen", "ov_hidden": "Body not clearly visible",
        "ov_detail": "hinge {h:.0f}° · lockout {l:.0f}°", "ov_torso": "torso {t:.0f}° from vertical",
        "ov_legend": "green good · red fix · grey not judged",
        "ov_ghost": "blue = best rep ({n})",
    },
    "pl": {
        "bad_type": "Nieobsługiwany typ pliku '{ext}'. Użyj MP4, MOV lub WebM.",
        "bad_lift": "Nieznane ćwiczenie '{lift}'.",
        "bad_crop": "Kadr musi być: całość, lewa lub prawa połowa.",
        "too_big": "Nagranie jest większe niż {mb} MB.",
        "bad_key": "Ten klucz wygląda na niepoprawny: 8–300 znaków, bez spacji.",
        "bad_model": "'{m}' nie jest poprawnym identyfikatorem modelu (np. openai/gpt-4o-mini).",
        "too_many_models": "Maksymalnie {n} modeli.",
        "fb_unjudged": ("Nie udało się ocenić tego nagrania: nie było wyraźnego widoku na pełne powtórzenie. "
                        "Nagraj zgodnie ze wskazówkami dla tego ćwiczenia: stabilny telefon, cały ruch w kadrze, nic nie zasłania."),
        "fb_all_pass": "Wszystkie mierzone elementy zaliczone ({n} {unit}). Nagrywaj kolejne serie, żeby śledzić zmiany w czasie.",
        "fb_main": "Główny problem: {fault} (widoczne: {unit} {where} z {total}).",
        "fb_also": "Także: {fault} ({unit} {where}).",
        "fb_next": "Następna seria: {cue}",
        "ov_hip": "Biodro", "ov_knee": "Kolano", "ov_elbow": "Łokieć",
        "ov_rep": "Powtórzenie {i} z {n}", "ov_part": "Część {i} z {n}",
        "ov_tempo": "w dół {d:.1f}s · w górę {u:.1f}s",
        "ov_fix": "Popraw: {what}", "ov_rep_good": "Powtórzenie wygląda dobrze", "ov_between": "Między powtórzeniami",
        "ov_good": "Wygląda dobrze", "ov_cant": "Nie da się ocenić: brak wyraźnego powtórzenia", "ov_hidden": "Ciało niewyraźnie widoczne",
        "ov_detail": "zgięcie {h:.0f}° · wyprost {l:.0f}°", "ov_torso": "tułów {t:.0f}° od pionu",
        "ov_legend": "zielony ok · czerwony źle · szary bez oceny",
        "ov_ghost": "niebieski = najlepsze powt. ({n})",
    },
}


def msg(lang: str | None, key: str, **kw) -> str:
    text = MESSAGES[norm(lang)].get(key) or MESSAGES["en"][key]
    return text.format(**kw)


def localize_exercise(cfg: dict, lang: str) -> dict:
    """Copy of an exercise config with name and check texts in `lang` (English where missing)."""
    lang = norm(lang)
    if lang == "en":
        return cfg
    out = dict(cfg)
    out["name"] = (cfg.get("i18n", {}).get(lang, {}) or {}).get("name", cfg["name"])
    out["checks"] = {}
    for cid, c in cfg["checks"].items():
        tr = (c.get("i18n", {}) or {}).get(lang, {}) or {}
        out["checks"][cid] = {**c, **{k: v for k, v in tr.items() if k in ("label", "short", "fault", "cue")}}
    out["columns"] = [{**c, **((c.get("i18n", {}) or {}).get(lang, {}) or {})} for c in cfg.get("columns", [])]
    return out
