"""Plumbline CLI.

    python cli.py video.mp4 --lift rdl [--crop 0,0.5,1,0.5] [--out out/] [--no-llm]

Outputs in --out: annotated.mp4, report.json, feedback.txt
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from plumbline import feedback, metrics, pose, render, rules


def analyze(video: str, lift: str = "rdl", crop: str | None = None, out: str = "out", use_llm: bool = True,
            on_step=None) -> dict:
    """on_step(step_number, label) is called as each stage starts (used by the web UI)."""
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = rules.load_exercise(lift)
    step = on_step or (lambda n, label: None)

    step(1, "Tracking your body")
    print(f"[1/4] Tracking pose in {video} ...")
    track = pose.extract(video, crop)
    found = float(np.mean(np.isfinite(track.lm[:, 23, 0])))
    print(f"      {len(track.t_ms)} frames, person found in {found:.0%}, {track.n_segments} segment(s)")

    step(2, "Measuring angles and reps")
    print("[2/4] Measuring angles and reps ...")
    series = metrics.compute_series(track)
    edited = track.n_segments > 3
    reps = [] if edited else metrics.find_reps(series, track)

    step(3, "Checking your form")
    print("[3/4] Applying rules ...")
    seg_verdicts = None
    if reps:
        results = [dict(id=r.index, checks=rules.evaluate_rep(cfg, r)) for r in reps]
        unit = "rep"
        detail = [r.as_dict() for r in reps]
    else:
        snaps = metrics.segment_snapshots(series, track)
        seg_verdicts = {s["segment"]: rules.evaluate_snapshot(cfg, s) for s in snaps}
        results = [dict(id=s["segment"] + 1, checks=seg_verdicts[s["segment"]]) for s in snaps]
        unit = "clip" if edited else "segment"
        detail = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()} for s in snaps]

    summary = feedback.summarize(cfg, results, unit)
    text, source = feedback.feedback(summary, use_llm=use_llm)

    step(4, "Drawing your annotated video")
    print("[4/4] Rendering annotated video ...")
    render.render(video, out_dir / "annotated.mp4", track, series, cfg, reps, seg_verdicts)

    report = dict(
        video=str(video), exercise=cfg["name"], side_analyzed=series.side, notes=track.notes,
        mode="reps" if reps else unit + "s", person_found_pct=round(found * 100, 1),
        results=results, detail=detail, drift=rules.drift(cfg, reps) if reps else [],
        summary=summary, feedback=text, feedback_source=source,
        checks_config={cid: {k: c[k] for k in ("label", "short", "metric", "phase", "min", "max", "cue") if k in c}
                       for cid, c in cfg["checks"].items()},
    )
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, default=float), encoding="utf-8")
    (out_dir / "feedback.txt").write_text(text + "\n", encoding="utf-8")
    print(f"\nFeedback ({source}):\n{text}\n\nSaved to {out_dir.resolve()}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Analyze exercise form from a video.")
    ap.add_argument("video")
    ap.add_argument("--lift", default="rdl")
    ap.add_argument("--crop", help="x,y,w,h as fractions, e.g. 0,0.5,1,0.5 for the bottom half")
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-llm", action="store_true", help="skip OpenRouter, use template feedback")
    a = ap.parse_args()
    analyze(a.video, a.lift, a.crop, a.out, use_llm=not a.no_llm)
