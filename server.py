"""Plumbline web app: FastAPI backend + static frontend.

    ..\.venv\Scripts\python.exe server.py        -> http://127.0.0.1:8000

Put OPENROUTER_API_KEY=... in a .env file next to this script for AI-worded feedback.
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
from plumbline.rules import EXERCISES_DIR, load_exercise  # noqa: E402

app = FastAPI(title="Plumbline")
executor = ThreadPoolExecutor(max_workers=1)  # MediaPipe is CPU-heavy: one video at a time
jobs: dict[str, dict] = {}
lock = threading.Lock()


def _job_id_ok(job_id: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{32}", job_id))


def _run(job_id: str, video: Path, lift: str, crop: str | None, use_llm: bool):
    def on_step(n, label):
        with lock:
            jobs[job_id].update(status="running", step=n, step_label=label)
    try:
        report = analyze(str(video), lift, crop, str(JOBS_DIR / job_id), use_llm=use_llm, on_step=on_step)
        with lock:
            jobs[job_id].update(status="done", step=5, report=report, finished=time.time())
    except Exception as e:
        traceback.print_exc()
        with lock:
            jobs[job_id].update(status="error", error=f"{type(e).__name__}: {e}")


@app.get("/api/exercises")
def exercises():
    out = []
    for f in sorted(EXERCISES_DIR.glob("*.yaml")):
        cfg = load_exercise(f.stem)
        out.append(dict(id=f.stem, name=cfg["name"], view=cfg.get("view", "side")))
    return dict(exercises=out, llm_available=bool(os.environ.get("OPENROUTER_API_KEY")))


@app.post("/api/analyze")
async def analyze_video(file: UploadFile = File(...), lift: str = Form("rdl"),
                        crop: str = Form("full"), use_llm: bool = Form(True)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Use MP4, MOV or WebM.")
    if not (EXERCISES_DIR / f"{lift}.yaml").exists() or not re.fullmatch(r"[a-z0-9_]+", lift):
        raise HTTPException(400, f"Unknown exercise '{lift}'.")
    if crop not in CROPS:
        raise HTTPException(400, "crop must be full, left or right.")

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
                raise HTTPException(413, f"Video is larger than {MAX_UPLOAD_MB} MB.")
            f.write(chunk)

    with lock:
        queued = sum(1 for j in jobs.values() if j["status"] in ("queued", "running"))
        jobs[job_id] = dict(id=job_id, status="queued", step=0, step_label="Waiting in line",
                            filename=file.filename, lift=lift, created=time.time(), queue_position=queued)
    executor.submit(_run, job_id, dest, lift, CROPS[crop], use_llm)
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
        out.append(dict(id=job_id, exercise=r.get("exercise", ""), total=s.get("total", 0), unit=s.get("unit", "rep"),
                        verdict=verdict, state="unknown" if not s.get("judged") else ("bad" if faults else "good"),
                        faults=faults, created=rep.stat().st_mtime, video_url=f"/api/jobs/{job_id}/video"))
        if len(out) >= limit:
            break
    return dict(jobs=out)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    if not _job_id_ok(job_id):
        raise HTTPException(404, "No such job.")
    with lock:
        job = jobs.get(job_id)
    if job is None:
        # Job finished in an earlier server run: rebuild from its saved report.
        rep = JOBS_DIR / job_id / "report.json"
        if rep.exists():
            import json
            return dict(id=job_id, status="done", step=5, report=json.loads(rep.read_text(encoding="utf-8")),
                        video_url=f"/api/jobs/{job_id}/video")
        raise HTTPException(404, "No such job.")
    resp = {k: v for k, v in job.items()}
    if job["status"] == "done":
        resp["video_url"] = f"/api/jobs/{job_id}/video"
    return JSONResponse(resp)


@app.get("/api/jobs/{job_id}/video")
def job_video(job_id: str):
    path = JOBS_DIR / job_id / "annotated.mp4"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "Video not ready.")
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/jobs/{job_id}/report")
def job_report(job_id: str):
    path = JOBS_DIR / job_id / "report.json"
    if not _job_id_ok(job_id) or not path.exists():
        raise HTTPException(404, "Report not ready.")
    return FileResponse(path, media_type="application/json", filename="plumbline-report.json")


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
