"""Plumbline CLI.

    python cli.py video.mp4 --lift rdl [--crop 0,0.5,1,0.5] [--out out/] [--no-llm]

Outputs in --out: annotated.mp4, report.json, feedback.txt
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np

from plumbline import feedback, i18n, metrics, pose, render, rules, view


def analyze(video: str, lift: str = "rdl", crop: str | None = None, out: str = "out", use_llm: bool = True,
            on_step=None, lang: str = "en") -> dict:
    """on_step(step_number, label) is called as each stage starts (used by the web UI)."""
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = rules.load_exercise(lift)
    lang = i18n.norm(lang)
    step = on_step or (lambda n, label: None)

    step(1, "Tracking your body")
    print(f"[1/4] Tracking pose in {video} ...")
    track = pose.extract(video, crop)
    found = float(np.mean(np.isfinite(track.lm[:, 23, 0])))
    print(f"      {len(track.t_ms)} frames, person found in {found:.0%}, {track.n_segments} segment(s)")
    # Lifts filmable from several angles (the bench): find the camera angle, keep that angle's checks.
    seen = view.detect(track) if cfg.get("views") else None
    cfg = view.resolve(cfg, seen and seen["view"])
    if seen:
        print(f"      camera angle: {cfg['view']} (shoulder width / arm length {seen['ratio']})")
    loc = i18n.localize_exercise(cfg, lang)   # check texts in the user's language, for feedback and the overlay

    step(2, "Measuring angles and reps")
    print("[2/4] Measuring angles and reps ...")
    series = metrics.compute_series(track, cfg)
    edited = track.n_segments > 3
    reps = [] if edited else metrics.find_reps(series, track, cfg)

    step(3, "Checking your form")
    print("[3/4] Applying rules ...")
    seg_verdicts = None
    if reps:
        results = [dict(id=r.index, checks=rules.evaluate_rep(cfg, r)) for r in reps]
        unit = "rep"
        sec = lambda f: round(float(track.t_ms[f]) / 1000, 2)  # noqa: E731
        detail = [dict(r.as_dict(), start_s=sec(r.start_f), bottom_s=sec(r.bottom_f), end_s=sec(r.end_f)) for r in reps]
    else:
        snaps = metrics.segment_snapshots(series, track, cfg)
        seg_verdicts = {s["segment"]: rules.evaluate_snapshot(cfg, s) for s in snaps}
        results = [dict(id=s["segment"] + 1, checks=seg_verdicts[s["segment"]]) for s in snaps]
        unit = "clip" if edited else "segment"
        detail = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()} for s in snaps]

    summary = feedback.summarize(loc, results, unit)
    text, source, note = feedback.feedback(summary, use_llm=use_llm, lang=lang)

    step(4, "Drawing your annotated video")
    print("[4/4] Rendering annotated video ...")
    ref = rules.reference_rep(reps, cfg)
    render.render(video, out_dir / "annotated.mp4", track, series, loc, reps, seg_verdicts, lang=lang, ghost=ref)
    worst = worst_rep(reps, results, track, cfg)
    if worst and not save_still(out_dir / "annotated.mp4", worst["frame"], out_dir / "worst.jpg"):
        worst = None

    report = dict(
        video=str(video), exercise=cfg["name"], lift=lift, lang=lang, side_analyzed=series.side, notes=track.notes,
        view=cfg.get("view", "side"), view_detected=bool(seen), view_ratio=seen and seen["ratio"],
        mode="reps" if reps else unit + "s", person_found_pct=round(found * 100, 1),
        results=results, detail=detail, drift=rules.drift(cfg, reps) if reps else [],
        reference_rep=ref.index if ref else None, worst=worst,
        summary=summary, feedback=text, feedback_source=source, feedback_note=note,
        checks_config={cid: {k: c[k] for k in ("label", "short", "metric", "phase", "at", "min", "max", "unit", "cue") if k in c}
                       for cid, c in cfg["checks"].items()},
        columns=[{k: c[k] for k in ("id", "metric", "at", "unit", "check") if k in c} for c in cfg.get("columns", [])],
        tempo_phase=(cfg.get("drift") or {}).get("tempo", "lowering"), tuned=bool(cfg.get("tuned", False)),
        style_note=rules.style_note(cfg, reps),
        drift_better=((cfg.get("drift") or {}).get("depth") or {}).get("better", "higher"),
    )
    report = json_safe(report)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, default=float), encoding="utf-8")
    (out_dir / "feedback.txt").write_text(text + "\n", encoding="utf-8")
    print(f"\nFeedback ({source}):\n{text}\n\nSaved to {out_dir.resolve()}")
    return report


def json_safe(x):
    """NaN and infinity become None. Lifts without a depth measure (bench, deadlifts) have NaN depths,
    and the web server refuses to send NaN as JSON, so those results would never load."""
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_safe(v) for v in x]
    return x


def _miss(check: dict, value) -> float:
    """How far past its limit a failed value is, as a fraction of the limit (0 if unknown)."""
    if value is None:
        return 0.0
    lim = check.get("min") if "min" in check and value < check["min"] else check.get("max")
    return abs(value - lim) / max(abs(lim), 1e-6) if lim is not None else 0.0


def worst_rep(reps, results, track, cfg=None) -> dict | None:
    """The rep with the most failed checks; on a tie, the one that missed its limits by the most.
    None when every rep passed."""
    checks = (cfg or {}).get("checks", {})
    fails = {r["id"]: [cid for cid, c in r["checks"].items() if c["passed"] is False] for r in results}
    miss = {r["id"]: sum(_miss(checks.get(cid, {}), r["checks"][cid].get("value")) for cid in fails[r["id"]])
            for r in results}
    bad = [r for r in reps if fails.get(r.index)]
    if not bad:
        return None
    r = max(bad, key=lambda r: (len(fails[r.index]), miss[r.index], -r.index))
    # Show the moment the fault happens: the bottom, or the top when only lockout-type checks failed.
    top_only = all(checks.get(cid, {}).get("phase") == "top" for cid in fails[r.index]) and checks
    f = int(getattr(r, "top_f", r.bottom_f) if top_only else r.bottom_f)
    return dict(rep=r.index, frame=f, time_s=round(float(track.t_ms[f]) / 1000, 2),
                checks=fails[r.index])


def save_still(video, frame: int, out) -> bool:
    """Save one frame of the annotated video (overlay and footer included) as a JPEG."""
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
    ok, img = cap.read()
    cap.release()
    return bool(ok) and cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 88])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Analyze exercise form from a video.")
    ap.add_argument("video")
    ap.add_argument("--lift", default="rdl")
    ap.add_argument("--crop", help="x,y,w,h as fractions, e.g. 0,0.5,1,0.5 for the bottom half")
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-llm", action="store_true", help="skip OpenRouter, use template feedback")
    ap.add_argument("--lang", default="en", choices=i18n.LANGS, help="language for feedback and the video overlay")
    a = ap.parse_args()
    analyze(a.video, a.lift, a.crop, a.out, use_llm=not a.no_llm, lang=a.lang)
