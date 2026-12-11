"""Which way the camera was pointing, worked out from the video itself.

Only lifts whose YAML has a `views:` block use this (today: the bench). Each view lists the checks
and table columns that can honestly be measured from it; `resolve` turns the lift's config into the
same flat shape every other lift has, so rep finding, rules, the overlay and feedback don't change.

How it tells the views apart: a straight arm pointing up looks the same length from any level
camera, so the arm at full extension is the yardstick. The two shoulders look far apart from the
foot end, closer at 45°, and almost on top of each other side-on.
"""
from __future__ import annotations

import copy

import numpy as np

from .metrics import L, R
from .pose import PoseTrack

VIEWS = ("front", "angled", "side")
# Shoulder width / arm length. Real proportions give about 0.6 straight on, 0.45 at 45° and near 0
# side-on. NOT TUNED: first guesses, not checked against real clips yet.
SIDE_BELOW = 0.25
FRONT_FROM = 0.55


def _arm_ref(lm: np.ndarray, S: dict) -> float:
    """Shoulder-to-wrist distance at the frames where the wrist is highest (arm straight up)."""
    sh, wr = lm[:, S["shoulder"], :2], lm[:, S["wrist"], :2]
    rise = sh[:, 1] - wr[:, 1]                          # image y grows downwards
    ok = np.isfinite(rise)
    if ok.sum() < 5:
        return float("nan")
    top = rise >= np.nanpercentile(rise, 90)
    return float(np.nanmedian(np.linalg.norm(sh[top] - wr[top], axis=1)))


def detect(track: PoseTrack) -> dict:
    """{"view": front|angled|side, "ratio": shoulder width / arm length or None}."""
    lm = track.lm
    refs = [r for r in (_arm_ref(lm, L), _arm_ref(lm, R)) if np.isfinite(r) and r > 0]
    width = np.linalg.norm(lm[:, L["shoulder"], :2] - lm[:, R["shoulder"], :2], axis=1)
    if not refs or not np.isfinite(width).any():
        return dict(view="side", ratio=None)     # can't tell: fall back to the oldest, best-tested checks
    ratio = float(np.nanmedian(width) / max(refs))
    view = "side" if ratio < SIDE_BELOW else "front" if ratio >= FRONT_FROM else "angled"
    return dict(view=view, ratio=round(ratio, 2))


def resolve(cfg: dict, view: str | None) -> dict:
    """The lift's config for one camera view: only that view's checks and columns, plus its overrides
    (rep signal, judging gate, which arm(s) to measure). Lifts without `views:` come back unchanged."""
    views = cfg.get("views")
    if not views:
        return cfg
    view = view if view in views else "side"
    v = views[view]
    out = copy.deepcopy({k: val for k, val in cfg.items() if k != "views"})
    out.update({k: copy.deepcopy(val) for k, val in v.items() if k not in ("checks", "columns")})
    out["checks"] = {cid: out["checks"][cid] for cid in v["checks"]}
    by_id = {c["id"]: c for c in out.get("columns", [])}
    out["columns"] = [by_id[cid] for cid in v.get("columns", [])]
    out["view"] = view
    return out
