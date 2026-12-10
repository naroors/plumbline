"""Exercise config (YAML) + measurements -> pass/fail findings. Code decides; the LLM never does."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

EXERCISES_DIR = Path(__file__).resolve().parent.parent / "exercises"

# Map config metric names to per-rep / per-snapshot field names.
REP_FIELD = dict(knee="bottom_knee_deg", shin="bottom_shin_deg", load_offset="bottom_load_offset",
                 head="max_head_deg", top_hip="top_hip_deg", torso="depth_torso_deg")


def load_exercise(name: str) -> dict:
    with open(EXERCISES_DIR / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def check_value(check: dict, value: float) -> bool | None:
    """True = pass, False = fail, None = couldn't measure."""
    if value is None or not np.isfinite(value):
        return None
    if "min" in check and value < check["min"]:
        return False
    if "max" in check and value > check["max"]:
        return False
    return True


def evaluate(cfg: dict, measures: dict) -> dict[str, dict]:
    """measures: metric-name -> value. Returns check-id -> {passed, value, ...}."""
    out = {}
    for cid, chk in cfg["checks"].items():
        v = measures.get(chk["metric"])
        out[cid] = dict(passed=check_value(chk, v), value=None if v is None or not np.isfinite(v) else round(float(v), 2),
                        label=chk["label"])
    return out


def evaluate_rep(cfg: dict, rep) -> dict[str, dict]:
    d = rep.as_dict()
    return evaluate(cfg, {m: d[f] for m, f in REP_FIELD.items()})


def evaluate_snapshot(cfg: dict, snap: dict) -> dict[str, dict]:
    if not snap.get("visible") or snap.get("torso", 0) < cfg.get("hinge_min_torso_deg", 30):
        # Never reached a hinge in this segment: only judge what applies to standing.
        return {cid: dict(passed=None, value=None, label=c["label"]) for cid, c in cfg["checks"].items()}
    return evaluate(cfg, snap)


def frame_line_status(cfg: dict, series, i: int) -> dict[str, bool | None]:
    """Per-frame colouring for the overlay: line name -> pass/fail/None."""
    status: dict[str, bool | None] = {}
    torso = series.torso[i]
    if not np.isfinite(torso):
        return status
    hinged = torso >= cfg.get("hinge_min_torso_deg", 30)
    values = dict(knee=series.knee[i], shin=series.shin[i], load_offset=series.load_offset[i],
                  head=series.head[i], top_hip=series.hip[i])
    for chk in cfg["checks"].values():
        if chk["phase"] == "bottom" and not hinged:
            continue
        if chk["phase"] == "top":
            continue  # lockout is judged per rep, not per frame
        res = check_value(chk, values.get(chk["metric"]))
        prev = status.get(chk["line"])
        status[chk["line"]] = res if prev is None else (prev and res)
    return status


def drift(cfg: dict, reps: list) -> list[dict]:
    """Compare every rep to the reference (best of the first three)."""
    if len(reps) < 3:
        return []
    ref = max(reps[:3], key=lambda r: r.depth_torso_deg)
    d = cfg.get("drift", {})
    flags = []
    for r in reps:
        depth_loss = ref.depth_torso_deg - r.depth_torso_deg
        tempo = 100 * (r.lowering_s - ref.lowering_s) / max(ref.lowering_s, 1e-6)
        item = dict(rep=r.index, depth_loss_deg=round(depth_loss, 1), lowering_change_pct=round(tempo, 0))
        item["flag_depth"] = depth_loss >= d.get("depth_loss_deg", 10)
        item["flag_tempo"] = abs(tempo) >= d.get("tempo_change_pct", 35)
        flags.append(item)
    return flags
