"""Turn the rule findings into plain words. Template always works; the LLM only rewords."""
from __future__ import annotations

import json
import os

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = os.environ.get("PLUMBLINE_MODEL", "meta/muse-ember-1.1:free")

SYSTEM_PROMPT = """You are a strength coach writing short feedback on one set of an exercise.
You receive JSON measured by software. Rules:
- Use ONLY the faults listed in "faults". Never invent other problems, muscles, injuries or numbers.
- If "faults" is empty, say the measured checks all passed, and give no correction.
- Write 2-3 short sentences in plain language, then one line starting with "Next set:" holding the single most important cue.
- Mention which reps or clips the main fault appeared in when given.
- No markdown, no emojis, no medical advice."""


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
                f = faults.setdefault(cid, dict(check=cid, label=c["label"], where=[],
                                                fault=cfg["checks"][cid]["fault"], cue=cfg["checks"][cid]["cue"]))
                f["where"].append(r["id"])
        judged += any_judged
    ordered = sorted(faults.values(), key=lambda f: -len(f["where"]))
    return dict(exercise=cfg["name"], unit=unit, total=len(results), judged=judged, faults=ordered)


def template_text(summary: dict) -> str:
    if summary["judged"] == 0:
        return ("I couldn't judge this video: I never saw a clear side view of a full hinge. "
                "Film from the side, phone at hip height, whole body in frame.")
    if not summary["faults"]:
        return (f"All measured checks passed on {summary['judged']} {summary['unit']}(s). "
                "Keep filming your sets so we can track drift over time.")
    top = summary["faults"][0]
    where = ", ".join(str(w) for w in top["where"])
    lines = [f"Main issue: {top['fault']} (seen in {summary['unit']} {where} of {summary['total']})."]
    for f in summary["faults"][1:3]:
        lines.append(f"Also: {f['fault']} ({summary['unit']} {', '.join(str(w) for w in f['where'])}).")
    lines.append(f"Next set: {top['cue']}")
    return " ".join(lines)


def llm_text(summary: dict, model: str = DEFAULT_MODEL, timeout: int = 60) -> str | None:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return None
    try:
        resp = requests.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=dict(model=model, temperature=0.3, max_tokens=1200, messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(summary)},
            ]),
            timeout=timeout,
        )
        if resp.status_code != 200:
            print(f"[feedback] OpenRouter returned {resp.status_code}: {resp.text[:300]}")
            if resp.status_code == 404 and model.endswith(":free"):
                print("[feedback] Tip: try PLUMBLINE_MODEL=meta/muse-ember-1.1 (without :free).")
            return None
        msg = resp.json()["choices"][0]["message"]
        text = msg.get("content")
        if not text:
            # Reasoning models can spend the whole token budget thinking and return no answer.
            print("[feedback] Model returned empty content (maybe all tokens went to reasoning); using template.")
            return None
        return text.strip()
    except Exception as e:  # network, 4xx/5xx, rate limit: fall back to the template
        print(f"[feedback] LLM unavailable ({type(e).__name__}: {e}); using template.")
        return None


def feedback(summary: dict, use_llm: bool = True) -> tuple[str, str]:
    """Returns (text, source) where source is 'llm' or 'template'."""
    if use_llm:
        t = llm_text(summary)
        if t:
            return t, "llm"
    return template_text(summary), "template"
