"""Exercise config (YAML) + measurements -> pass/fail findings. Code decides; the LLM never does."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

EXERCISES_DIR = Path(__file__).resolve().parent.parent / "exercises"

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


def check_key(chk: dict) -> str:
    """The measured value a check reads: its metric at its phase, or at "max"/"min" over the rep."""
    return f"{chk['metric']}@{chk.get('at', chk['phase'])}"


def evaluate(cfg: dict, measures: dict) -> dict[str, dict]:
    """measures: "metric@at" -> value. Returns check-id -> {passed, value, ...}."""
    out = {}
    for cid, chk in cfg["checks"].items():
        v = measures.get(check_key(chk))
        out[cid] = dict(passed=check_value(chk, v), value=None if v is None or not np.isfinite(v) else round(float(v), 2),
                        label=chk["label"])
    return out


def evaluate_rep(cfg: dict, rep) -> dict[str, dict]:
    return evaluate(cfg, rep.values)


def _gate(cfg: dict) -> dict:
    """When "bottom" checks apply: e.g. the RDL only once the torso has tipped 30°."""
    if "judge_when" in cfg:
        return cfg["judge_when"]
    return {"metric": "torso", "min": cfg.get("hinge_min_torso_deg", 30)}


def _gate_open(gate: dict, value) -> bool:
    if value is None or not np.isfinite(value):
        return False
    return not (("min" in gate and value < gate["min"]) or ("max" in gate and value > gate["max"]))


def evaluate_snapshot(cfg: dict, snap: dict) -> dict[str, dict]:
    gate = _gate(cfg)
    gv = snap.get(f"{gate['metric']}@bottom", snap.get(gate["metric"]))
    if not snap.get("visible") or not _gate_open(gate, gv):
        # Never got into the lift in this segment: nothing to judge.
        return {cid: dict(passed=None, value=None, label=c["label"]) for cid, c in cfg["checks"].items()}
    return evaluate(cfg, snap)


def frame_line_status(cfg: dict, series, i: int) -> dict[str, bool | None]:
    """Per-frame colouring for the overlay: line name -> pass/fail/None."""
    status: dict[str, bool | None] = {}
    gate = _gate(cfg)
    gv = series.sig[gate["metric"]][i]
    if not np.isfinite(gv):
        return status
    inside = _gate_open(gate, gv)
    for chk in cfg["checks"].values():
        if chk["phase"] == "top":
            continue  # lockout is judged per rep, not per frame
        if not inside:
            continue
        res = check_value(chk, series.sig[chk["metric"]][i])
        prev = status.get(chk["line"])
        status[chk["line"]] = res if prev is None else (prev and res)
    return status


def style_note(cfg: dict, reps: list) -> dict | None:
    """A soft hint that the set looks like another style of the lift (e.g. sumo picked as conventional).
    Never a fault: it doesn't change any verdict and isn't given to the coach as a finding."""
    sn = cfg.get("style_note")
    if not sn or not reps:
        return None
    vals = [r.values.get(f"{sn['metric']}@{sn['at']}") for r in reps]
    vals = [v for v in vals if v is not None and np.isfinite(v)]
    if not vals:
        return None
    med = float(np.median(vals))
    if ("below" in sn and med < sn["below"]) or ("above" in sn and med > sn["above"]):
        return dict(suggest=sn.get("suggest"), value=round(med))
    return None


def _depth(cfg: dict):
    return (cfg.get("drift") or {}).get("depth")


def _tempo_phase(cfg: dict) -> str:
    return (cfg.get("drift") or {}).get("tempo", "lowering")


def reference_rep(reps: list, cfg: dict | None = None):
    """Your own best rep among the first three, before fatigue sets in: the deepest one, or for
    lifts without a depth measure (deadlift, bench) the fastest one up."""
    if len(reps) < 3:
        return None
    first = reps[:3]
    d = _depth(cfg or {}) if cfg is not None else {"better": "higher"}
    if d:
        sign = 1 if d.get("better", "higher") == "higher" else -1
        ok = [r for r in first if np.isfinite(r.depth)]
        if ok:
            return max(ok, key=lambda r: sign * r.depth)
    return min(first, key=lambda r: getattr(r, _tempo_phase(cfg or {}) + "_s"))


def drift(cfg: dict, reps: list) -> list[dict]:
    """Compare every rep to the reference (best of the first three)."""
    ref = reference_rep(reps, cfg)
    if ref is None:
        return []
    d, dc = _depth(cfg), cfg.get("drift", {})
    phase = _tempo_phase(cfg) + "_s"
    flags = []
    for r in reps:
        item = dict(rep=r.index)
        if d:
            sign = 1 if d.get("better", "higher") == "higher" else -1
            loss = sign * (ref.depth - r.depth)
            item["depth_loss"] = round(float(loss), 2)
            item["flag_depth"] = bool(loss >= d.get("loss", dc.get("depth_loss_deg", 10)))
        tempo = 100 * (getattr(r, phase) - getattr(ref, phase)) / max(getattr(ref, phase), 1e-6)
        item["tempo_change_pct"] = round(float(tempo), 0)
        item["flag_tempo"] = bool(abs(tempo) >= dc.get("tempo_change_pct", 35))
        flags.append(item)
    return flags
