"""Turn the rule findings into plain words. Template always works; the LLM only rewords."""
from __future__ import annotations

import json

import requests

from . import i18n, settings

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = """You are a strength coach writing short feedback on one set of an exercise.
You receive JSON measured by software. Rules:
- Use ONLY the faults listed in "faults". Never invent other problems, muscles, injuries or numbers.
- If "faults" is empty, say the measured checks all passed, and give no correction.
- Write 2-3 short sentences in plain language, then one line starting with "Next set:" holding the single most important cue.
- Mention which reps or clips the main fault appeared in when given.
- No markdown, no emojis, no medical advice."""

LANG_RULE = {
    "pl": ('\n- Write everything in Polish (natural, informal "ty" form). The last line starts with '
           '"Następna seria:" instead of "Next set:".'),
}


def summarize(cfg: dict, results: list[dict], unit: str) -> dict:
    """results: list of {id, checks}. Returns a compact JSON-able summary for template/LLM."""
    faults: dict[str, dict] = {}
    judged = 0
    for r in results:
        any_judged = False
        for cid, c in r["checks"].items():
            if c["passed"] is None:
                continue
            any_judged = True
            if c["passed"] is False:
                f = faults.setdefault(cid, dict(check=cid, label=cfg["checks"][cid]["label"], where=[],
                                                fault=cfg["checks"][cid]["fault"], cue=cfg["checks"][cid]["cue"]))
                f["where"].append(r["id"])
        judged += any_judged
    ordered = sorted(faults.values(), key=lambda f: -len(f["where"]))
    return dict(exercise=cfg["name"], unit=unit, total=len(results), judged=judged, faults=ordered)


def template_text(summary: dict, lang: str = "en") -> str:
    m = lambda key, **kw: i18n.msg(lang, key, **kw)  # noqa: E731
    if summary["judged"] == 0:
        return m("fb_unjudged")
    if not summary["faults"]:
        n = summary["judged"]
        return m("fb_all_pass", n=n, unit=i18n.unit(lang, summary["unit"], n))
    top = summary["faults"][0]
    where = ", ".join(str(w) for w in top["where"])
    lines = [m("fb_main", fault=top["fault"].rstrip("."), unit=i18n.unit_list(lang, summary["unit"], len(top["where"])),
               where=where, total=summary["total"])]
    for f in summary["faults"][1:3]:
        lines.append(m("fb_also", fault=f["fault"].rstrip("."), unit=i18n.unit_list(lang, summary["unit"], len(f["where"])),
                       where=", ".join(str(w) for w in f["where"])))
    lines.append(m("fb_next", cue=top["cue"]))
    return " ".join(lines)


def llm_text(summary: dict, model: str | None = None, timeout: int = 60,
             lang: str = "en") -> tuple[str | None, str | None]:
    """Returns (text, None) on success or (None, reason_code) when the template has to be used.
    Reason codes (no_key, rejected, no_credits, model_not_found, rate_limited, error_<status>, empty,
    unreachable) are translated by the page.
    Key and model are read now, not at import, so a change in settings applies to the next set."""
    key = settings.api_key()
    if not key:
        return None, "no_key"
    model = model or settings.model()
    try:
        resp = requests.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=dict(model=model, temperature=0.3, max_tokens=1200, messages=[
                {"role": "system", "content": SYSTEM_PROMPT + LANG_RULE.get(lang, "")},
                {"role": "user", "content": json.dumps(summary)},
            ]),
            timeout=timeout,
        )
        if resp.status_code != 200:
            print(f"[feedback] OpenRouter returned {resp.status_code} for {model}: {resp.text[:300]}")
            reason = {401: "rejected", 402: "no_credits", 404: "model_not_found", 429: "rate_limited"}
            return None, reason.get(resp.status_code, f"error_{resp.status_code}")
        msg = resp.json()["choices"][0]["message"]
        text = msg.get("content")
        if not text:
            # Reasoning models can spend the whole token budget thinking and return no answer.
            print("[feedback] Model returned empty content (maybe all tokens went to reasoning); using template.")
            return None, "empty"
        return text.strip(), None
    except Exception as e:  # network, bad JSON, timeout: fall back to the template
        print(f"[feedback] LLM unavailable ({type(e).__name__}: {e}); using template.")
        return None, "unreachable"


def feedback(summary: dict, use_llm: bool = True, lang: str = "en") -> tuple[str, str, str | None]:
    """Returns (text, source, note): source is 'llm' or 'template'; note is a code saying why the AI wasn't used.
    `summary` should already carry fault/cue text in `lang` (see i18n.localize_exercise)."""
    lang = i18n.norm(lang)
    note = None
    if use_llm:
        t, note = llm_text(summary, lang=lang)
        if t:
            return t, "llm", None
    return template_text(summary, lang), "template", note
