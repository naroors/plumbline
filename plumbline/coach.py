"""Chat with an AI coach about one analysed set.

The coach never sees the video. It gets a whitelisted summary of what the rules measured (no file
paths, no frame data) and the chat so far. What happened in the set comes only from those numbers;
causes, drills and plans are general coaching knowledge, and the prompt makes it say which is which.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from . import i18n, settings
from .feedback import OPENROUTER_URL

MAX_USER_CHARS = 2000      # one message from the user
HISTORY_SENT = 20          # most recent messages sent to the model with each question
HISTORY_KEPT = 200         # messages kept on disk per set
MAX_TOKENS = 3000          # room for a multi-week plan

SYSTEM_PROMPT = """You are an experienced, friendly strength coach chatting with a lifter about ONE set they filmed.
You did NOT watch the video. Software tracked their joints and measured angles; you receive those measurements as JSON
("set"). Be clear about that if they ask what you saw.

Two kinds of statements, never mixed up:
1. FACTS ABOUT THIS SET come only from "set": the checks, their limits, which reps passed or failed, the values, drift
   between reps, the worst rep. Quote rep numbers and values when useful. Never invent a fault, number or rep.
   - A check with "not judged" reps means it could not be measured there, not that it passed.
   - If "tuned" is false, the limits for this lift are first guesses: say a verdict near a limit may be wrong.
   - "not_measurable" lists things the camera angle cannot show. Never claim to know about them; you may say what to
     film or feel for instead.
   - You cannot change a verdict. You can explain what the number means and its limits.
   - If "judged" is 0, nothing could be measured: say so and help them film a better clip instead of coaching form.
2. GENERAL COACHING (likely causes, mobility, strength gaps, drills, cues, programming) is your own knowledge, not a
   measurement. Present causes as possibilities ("often", "can be"), and give a quick self-test to check each one.
   Mobility and strength were NOT measured: only suggest them as possible reasons for a measured fault.

When they ask for weak points or a plan:
- Rank weak points by how much they showed in the data (how many reps failed, how far past the limit).
- Before a detailed plan, if you don't know them yet, ask briefly about: goal, training experience, how many days a
  week and how long, equipment, and any pain or injuries. Ask at most these in one message, then wait.
- A plan should be specific: weeks, sessions, exercises, sets x reps or time, technique drills for the measured faults,
  mobility work only for the likely causes, and how to retest (film the same lift the same way and compare).
- Keep the lifter's long-term health first: no maxing out on a faulty pattern, sensible progression.

Pain, numbness or injury: don't diagnose; tell them to see a physiotherapist or doctor, and keep advice to what is safe.
Style: plain language, short paragraphs. Formatting the chat shows well: "## " short section headings, "- " bullet
lists, "1. " numbered steps, **bold** for a few key words, and a small table only for a weekly plan. No emojis, no HTML,
no code blocks."""

LANG_RULE = {"pl": '\nWrite everything in Polish (natural, informal "ty" form).'}

NOT_MEASURABLE = {
    "rdl": ["rounded or arched back (no points along the spine)", "anything seen only from the front"],
    "squat": ["knees caving in (front view)", "rounded or arched back", "bar position on the back"],
    "deadlift": ["rounded or arched back", "bar path in centimetres", "grip"],
    "sumo": ["stance width and toe angle (front view)", "knees tracking over the toes (front view)",
             "true knee and shin angles at the start (the legs point partly at the camera side-on)",
             "rounded or arched back", "grip"],
    "bench": ["elbow flare, grip width and a tilting bar (they need the foot-end view)", "arch and leg drive",
              "where exactly the bar touches"],
}
# Lifts whose camera angle is found from the video: what each angle can't show.
NOT_MEASURABLE_BY_VIEW = {
    "bench": {
        "front": ["arch and leg drive", "where exactly on the chest the bar touches",
                  "an elbow bend towards the feet at lockout (hidden when filmed end-on)"],
        "angled": ["elbow flare and a tilting bar (they need the foot-end view)", "arch and leg drive",
                   "where exactly the bar touches"],
        "side": NOT_MEASURABLE["bench"],
    },
}


def _lift_of(report: dict) -> str:
    return report.get("lift") or "rdl"   # sets saved before lifts were stored are RDL sets


def context(report: dict, cfg: dict | None = None) -> dict:
    """What the coach may see. Built only from whitelisted fields, in old and new report formats.
    cfg: the lift's config already localized (i18n.localize_exercise), for labels in the chat language."""
    lift = _lift_of(report)
    s = report.get("summary") or {}
    ccfg = report.get("checks_config") or {}
    text = lambda cid, k: ((cfg or {}).get("checks", {}).get(cid, {}).get(k)   # noqa: E731
                           or ccfg.get(cid, {}).get(k))
    unit_word = s.get("unit", "rep")
    checks = {}
    for cid, c in ccfg.items():
        failed, passed, unjudged, values = [], [], [], {}
        for r in report.get("results", []):
            res = (r.get("checks") or {}).get(cid) or {}
            (failed if res.get("passed") is False else passed if res.get("passed") is True else unjudged).append(r["id"])
            if res.get("value") is not None:
                values[str(r["id"])] = res["value"]
        unit = c.get("unit", "" if c.get("metric") in ("load_offset", "load_abs", "hip_depth", "heel_lift",
                                                       "shoulder_ahead", "bar_over_shoulder") else "°")
        checks[cid] = {k: v for k, v in dict(
            label=text(cid, "label"), measured_at=c.get("at", c.get("phase")), min=c.get("min"), max=c.get("max"),
            unit=unit or "ratio", fault=text(cid, "fault"), cue=text(cid, "cue"),
            **{f"{unit_word}s_failed": failed, f"{unit_word}s_passed": passed, f"{unit_word}s_not_judged": unjudged},
            values=values).items() if v not in (None, "", [], {})}
    reps = [{k: d[k] for k in ("index", "lowering_s", "rising_s", "segment", "t_start", "t_end") if k in d}
            for d in report.get("detail", []) if isinstance(d, dict)]
    drift_keys = ("rep", "depth_loss", "depth_loss_deg", "tempo_change_pct", "lowering_change_pct", "flag_depth", "flag_tempo")
    worst = report.get("worst") or None
    return {k: v for k, v in dict(
        lift=(cfg or {}).get("name") or report.get("exercise") or lift,
        tuned=report.get("tuned", lift == "rdl"),
        unit=unit_word,
        mode=report.get("mode"),
        total=s.get("total"), judged=s.get("judged"),
        side_filmed=report.get("side_analyzed"),
        camera_view=report.get("view") if report.get("view_detected") else None,
        body_found_pct=report.get("person_found_pct"),
        faults=[{"check": f.get("check"), "label": text(f.get("check"), "label") or f.get("label"),
                 "where": f.get("where")} for f in s.get("faults", [])],
        checks=checks,
        reps=reps,
        drift=[{k: x[k] for k in drift_keys if k in x} for x in report.get("drift", [])],
        best_rep=report.get("reference_rep"),
        worst_rep={"rep": worst.get("rep"), "failed": worst.get("checks")} if worst else None,
        not_measurable=NOT_MEASURABLE_BY_VIEW.get(lift, {}).get(report.get("view") or "side")
        or NOT_MEASURABLE.get(lift, []),
    ).items() if v not in (None, [], {})}


# ---------- history on disk (out/jobs/<id>/chat.json) ----------

def load(job_dir: Path) -> list[dict]:
    try:
        data = json.loads((job_dir / "chat.json").read_text(encoding="utf-8"))
        return [m for m in data.get("messages", []) if m.get("role") in ("user", "assistant")]
    except (OSError, ValueError):
        return []


def save(job_dir: Path, messages: list[dict]) -> None:
    tmp = job_dir / "chat.json.tmp"
    tmp.write_text(json.dumps({"messages": messages[-HISTORY_KEPT:]}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(job_dir / "chat.json")


def clear(job_dir: Path) -> None:
    (job_dir / "chat.json").unlink(missing_ok=True)


def ask(report: dict, history: list[dict], question: str, lang: str = "en", cfg: dict | None = None,
        timeout: int = 120) -> tuple[str | None, str | None, bool]:
    """Returns (reply, None, cut_short) or (None, reason_code, False). Reason codes match feedback.llm_text."""
    key = settings.api_key()
    if not key:
        return None, "no_key", False
    lang = i18n.norm(lang)
    msgs = [{"role": "system", "content": SYSTEM_PROMPT + LANG_RULE.get(lang, "")},
            {"role": "system", "content": "set = " + json.dumps(context(report, cfg), ensure_ascii=False)}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in history[-HISTORY_SENT:]]
    msgs.append({"role": "user", "content": question})
    model = settings.model()
    try:
        resp = requests.post(OPENROUTER_URL, timeout=timeout,
                             headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                             json=dict(model=model, temperature=0.4, max_tokens=MAX_TOKENS, messages=msgs))
        if resp.status_code != 200:
            print(f"[coach] OpenRouter returned {resp.status_code} for {model}: {resp.text[:300]}")
            reason = {401: "rejected", 402: "no_credits", 404: "model_not_found", 429: "rate_limited"}
            return None, reason.get(resp.status_code, f"error_{resp.status_code}"), False
        choice = resp.json()["choices"][0]
        text = (choice.get("message") or {}).get("content")
        if not text or not text.strip():
            return None, "empty", False
        return text.strip(), None, choice.get("finish_reason") == "length"
    except Exception as e:
        print(f"[coach] LLM unavailable ({type(e).__name__}: {e})")
        return None, "unreachable", False


def message(role: str, content: str, **extra) -> dict:
    return dict(role=role, content=content, t=round(time.time()), **extra)
