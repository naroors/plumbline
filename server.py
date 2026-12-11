"""Plumbline web app: FastAPI backend + static frontend.

    ..\.venv\Scripts\python.exe server.py        -> http://127.0.0.1:8000

For AI-worded feedback, add an OpenRouter key and pick a model under Settings in the app
(saved to settings.json), or put OPENROUTER_API_KEY=... in a .env file next to this script.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT / "uploads"
JOBS_DIR = ROOT / "out" / "jobs"
WEB = ROOT / "web"
MAX_UPLOAD_MB = 300
ALLOWED_EXT = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
CROPS = {"full": None, "left": "0,0,0.5,1", "right": "0.5,0,0.5,1"}


def _load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)\s*$", line)
            if m and m.group(1) not in os.environ:
                os.environ[m.group(1)] = m.group(2).strip().strip('"').strip("'")


_load_dotenv()
from cli import analyze  # noqa: E402  (import after env is loaded)
from plumbline import coach, i18n, settings  # noqa: E402
from plumbline.rules import EXERCISES_DIR, load_exercise  # noqa: E402

app = FastAPI(title="Plumbline")
executor = ThreadPoolExecutor(max_workers=1)  # MediaPipe is CPU-heavy: one video at a time
jobs: dict[str, dict] = {}
lock = threading.Lock()


def _job_id_ok(job_id: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{32}", job_id))


def _run(job_id: str, video: Path, lift: str, crop: str | None, use_llm: bool, lang: str):
    def on_step(n, label):
        with lock:
            jobs[job_id].update(status="running", step=n, step_label=label)
    try:
        report = analyze(str(video), lift, crop, str(JOBS_DIR / job_id), use_llm=use_llm, on_step=on_step, lang=lang)
        with lock:
            jobs[job_id].update(status="done", step=5, report=report, finished=time.time())
    except Exception as e:
        traceback.print_exc()
        with lock:
            jobs[job_id].update(status="error", error=f"{type(e).__name__}: {e}")


@app.get("/api/exercises")
def exercises():
    out = []
    cfgs = [(f.stem, load_exercise(f.stem)) for f in EXERCISES_DIR.glob("*.yaml")]
    for stem, cfg in sorted(cfgs, key=lambda x: (x[1].get("order", 99), x[0])):
        texts = ("label", "short", "fault", "cue")
        depth = (cfg.get("drift") or {}).get("depth") or {}
        out.append(dict(id=stem, name=cfg["name"], view=cfg.get("view", "side"), tuned=bool(cfg.get("tuned", False)),
                        i18n={lang: {"name": v.get("name")} for lang, v in (cfg.get("i18n") or {}).items()},
                        checks={cid: {**{k: c[k] for k in texts if k in c}, "i18n": c.get("i18n") or {}}
                                for cid, c in cfg["checks"].items()},
                        columns=[{k: c[k] for k in ("id", "label", "unit", "note", "i18n") if k in c} for c in cfg.get("columns", [])],
                        drift={k: depth[k] for k in ("label", "note", "unit", "i18n") if k in depth},
                        style_note={k: v for k, v in (cfg.get("style_note") or {}).items() if k in ("text", "suggest", "i18n")},
                        film=cfg.get("film"), film_figure=cfg.get("film_figure", True),
                        film_i18n={lang: v["film"] for lang, v in (cfg.get("i18n") or {}).items() if v.get("film")}))
    return dict(exercises=out, llm_available=bool(settings.api_key()), langs=list(i18n.LANGS))


_locale_cache: dict = {}


@app.get("/api/locale")
def locale():
    """Which country this computer's internet connection appears to be in, to *suggest* a language.
    The browser asks the user before switching. Only the country code is kept, in memory; the IP is not."""
    if os.environ.get("PLUMBLINE_COUNTRY_LOOKUP", "").lower() in ("off", "0", "no", "false"):
        return dict(country=None, suggested=None)   # switched off: no outside request at all
    if "country" not in _locale_cache:
        import requests
        country = None
        for url, parse in (("https://api.country.is/", lambda r: r.json().get("country")),
                           ("https://ipapi.co/country/", lambda r: r.text.strip())):
            try:
                r = requests.get(url, timeout=3, headers={"User-Agent": "Mozilla/5.0"})
                c = parse(r) if r.ok else None
                if isinstance(c, str) and re.fullmatch(r"[A-Z]{2}", c):
                    country = c
                    break
            except Exception:
                continue
        _locale_cache["country"] = country   # cache a failure too, so a blocked network isn't retried each visit
    country = _locale_cache["country"]
    return dict(country=country, suggested=i18n.COUNTRY_LANG.get(country) if country else None)


@app.post("/api/analyze")
async def analyze_video(file: UploadFile = File(...), lift: str = Form("rdl"),
                        crop: str = Form("full"), use_llm: bool = Form(True), lang: str = Form("en")):
    lang = i18n.norm(lang)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, i18n.msg(lang, "bad_type", ext=ext))
    if not (EXERCISES_DIR / f"{lift}.yaml").exists() or not re.fullmatch(r"[a-z0-9_]+", lift):
        raise HTTPException(400, i18n.msg(lang, "bad_lift", lift=lift[:40]))
    if crop not in CROPS:
        raise HTTPException(400, i18n.msg(lang, "bad_crop"))

    job_id = uuid.uuid4().hex
    dest_dir = UPLOADS / job_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"input{ext}"
    size = 0
    with open(dest, "wb") as f:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_MB << 20:
                f.close()
                shutil.rmtree(dest_dir, ignore_errors=True)
                raise HTTPException(413, i18n.msg(lang, "too_big", mb=MAX_UPLOAD_MB))
            f.write(chunk)

    with lock:
        queued = sum(1 for j in jobs.values() if j["status"] in ("queued", "running"))
        jobs[job_id] = dict(id=job_id, status="queued", step=0, step_label="Waiting in line",
                            filename=file.filename, lift=lift, created=time.time(), queue_position=queued)
    executor.submit(_run, job_id, dest, lift, CROPS[crop], use_llm, lang)
    return dict(job_id=job_id)


@app.get("/api/jobs")
def recent_jobs(limit: int = 12):
    """Finished analyses on disk, newest first, for the 'recent sets' column."""
    import json
    out = []
    for rep in sorted(JOBS_DIR.glob("*/report.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        job_id = rep.parent.name
        if not _job_id_ok(job_id) or not (rep.parent / "annotated.mp4").exists():
            continue
        try:
            r = json.loads(rep.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s, cfg = r.get("summary", {}), r.get("checks_config", {})
        faults = [f.get("check") for f in s.get("faults", [])]
        if not s.get("judged"):
            verdict = "not judged"
        elif faults:
            verdict = cfg.get(faults[0], {}).get("short") or s["faults"][0].get("label", "fix")
        else:
            verdict = "solid set"
        out.append(dict(id=job_id, exercise=r.get("exercise", ""), lift=r.get("lift", "rdl"), total=s.get("total", 0), unit=s.get("unit", "rep"),
                        verdict=verdict, state="unknown" if not s.get("judged") else ("bad" if faults else "good"),
                        faults=faults, created=rep.stat().st_mtime, video_url=f"/api/jobs/{job_id}/video"))
        if len(out) >= limit:
            break
    return dict(jobs=out)


def s_ex(report: dict):
    return (report.get("summary") or {}).get("exercise")


def _cfg_for(report: dict) -> dict | None:
    """The lift config a saved report was made with: by its stored lift, or by exercise name for old sets."""
    for f in EXERCISES_DIR.glob("*.yaml"):
        c = load_exercise(f.stem)
        names = {c["name"]} | {i18n.localize_exercise(c, l)["name"] for l in i18n.LANGS}
        if f.stem == report.get("lift") or report.get("exercise") in names or s_ex(report) in names:
            return c
    return None


def _notes_in(report: dict, lang: str) -> dict:
    """Template notes are made only from the stored findings, so they can be rebuilt in any language.
    AI-written notes can't (that would need a new AI call), so they keep the language they were written in."""
    if not report or report.get("feedback_source") != "template" or "summary" not in report:
        return report
    from plumbline import feedback as fb
    cfg = _cfg_for(report)
    if cfg is None:
        return report
    loc = i18n.localize_exercise(cfg, lang)
    s = dict(report["summary"], exercise=loc["name"])
    s["faults"] = [{**f, **{k: loc["checks"].get(f["check"], {}).get(k, f[k]) for k in ("label", "fault", "cue")}}
                   for f in s.get("faults", [])]
    return {**report, "summary": s, "feedback": fb.template_text(s, lang), "lang": lang}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, lang: str = "en"):
    lang = i18n.norm(lang)
    if not _job_id_ok(job_id):
        raise HTTPException(404, "No such job.")
    with lock:
        job = jobs.get(job_id)
    if job is None:
        # Job finished in an earlier server run: rebuild from its saved report.
        rep = JOBS_DIR / job_id / "report.json"
        if rep.exists():
            import json
            return dict(id=job_id, status="done", step=5,
                        report=_notes_in(json.loads(rep.read_text(encoding="utf-8")), lang),
                        video_url=f"/api/jobs/{job_id}/video")
        raise HTTPException(404, "No such job.")
    resp = {k: v for k, v in job.items()}
    if job["status"] == "done":
        resp["video_url"] = f"/api/jobs/{job_id}/video"
        resp["report"] = _notes_in(job.get("report"), lang)
    return JSONResponse(resp)


@app.get("/api/jobs/{job_id}/video")
def job_video(job_id: str):
    path = JOBS_DIR / job_id / "annotated.mp4"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "Video not ready.")
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/jobs/{job_id}/worst.jpg")
def job_worst(job_id: str):
    path = JOBS_DIR / job_id / "worst.jpg"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "No still for this set.")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/jobs/{job_id}/report")
def job_report(job_id: str):
    path = JOBS_DIR / job_id / "report.json"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "Report not ready.")
    return FileResponse(path, media_type="application/json", filename="plumbline-report.json")


# ---------- coach chat about one set ----------
# The AI gets the set's measurements (plumbline/coach.py), never the video. One question at a time per set.
_chat_busy: set[str] = set()


class ChatIn(BaseModel):
    message: str
    lang: str = "en"


def _chat_job(job_id: str) -> tuple[Path, dict]:
    import json
    path = JOBS_DIR / job_id / "report.json"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "No such set.")
    return path.parent, json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/jobs/{job_id}/chat")
def chat_history(job_id: str):
    job_dir, _ = _chat_job(job_id)
    return dict(messages=coach.load(job_dir), available=bool(settings.api_key()), model=settings.model())


@app.post("/api/jobs/{job_id}/chat")
def chat_ask(job_id: str, body: ChatIn):
    job_dir, report = _chat_job(job_id)
    q = body.message.strip()
    if not q:
        raise HTTPException(400, "empty")
    if len(q) > coach.MAX_USER_CHARS:
        raise HTTPException(400, "too_long")
    with lock:
        if job_id in _chat_busy:
            raise HTTPException(409, "busy")
        _chat_busy.add(job_id)
    try:   # the AI call runs outside the jobs lock: it can take a minute
        lang = i18n.norm(body.lang)
        cfg = _cfg_for(report)
        history = coach.load(job_dir)
        reply, why, cut = coach.ask(report, history, q, lang=lang,
                                    cfg=i18n.localize_exercise(cfg, lang) if cfg else None)
        if reply is None:
            raise HTTPException(502, why)
        history += [coach.message("user", q), coach.message("assistant", reply, **({"cut_short": True} if cut else {}))]
        coach.save(job_dir, history)
        return dict(messages=history)
    finally:
        with lock:
            _chat_busy.discard(job_id)


@app.delete("/api/jobs/{job_id}/chat")
def chat_clear(job_id: str):
    job_dir, _ = _chat_job(job_id)
    coach.clear(job_dir)
    return dict(messages=[])


class SettingsIn(BaseModel):
    api_key: str | None = None      # a new key; omit to keep the saved one
    clear_key: bool = False
    models: list[str] | None = None
    model: str | None = None
    lang: str = "en"                # language for error messages


@app.get("/api/settings")
def get_settings():
    return settings.public()


# JSON body only: a page on another site can't send JSON here without a CORS preflight, which this server refuses.
@app.put("/api/settings")
def put_settings(body: SettingsIn):
    try:
        return settings.update(api_key_new=body.api_key, clear_key=body.clear_key,
                               models_new=body.models, model_new=body.model)
    except settings.SettingsError as e:
        raise HTTPException(400, i18n.msg(body.lang, e.key, **e.kw))


class _FreshStatic(StaticFiles):
    """Make the browser revalidate the page's files, so an old index.html never runs with a newer app.js."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", _FreshStatic(directory=WEB, html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
