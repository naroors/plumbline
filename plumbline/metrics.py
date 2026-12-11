"""Landmarks -> named per-frame signals -> reps with per-rep measurements.

Every lift uses the same signals; its YAML picks which one counts reps, which joints must be
visible, and which signal values (at the bottom, at the top, or the most/least over a rep) its checks read.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import find_peaks, savgol_filter

from .pose import PoseTrack

# MediaPipe landmark indices
L = dict(ear=7, shoulder=11, elbow=13, wrist=15, hip=23, knee=25, ankle=27, heel=29, toe=31)
R = dict(ear=8, shoulder=12, elbow=14, wrist=16, hip=24, knee=26, ankle=28, heel=30, toe=32)

MIN_VISIBILITY = 0.5          # per-joint confidence needed to trust a frame
MIN_VISIBLE_FRACTION = 0.6    # share of trusted frames needed to judge a segment
DEFAULT_TRACK = ("shoulder", "hip", "knee", "ankle")

# Each signal and the joints it is computed from (its own visibility gate).
SIGNALS = {
    "hip": ("shoulder", "hip", "knee"),            # shoulder-hip-knee angle (180 = standing tall)
    "knee": ("hip", "knee", "ankle"),              # hip-knee-ankle angle (180 = straight leg)
    "torso": ("shoulder", "hip"),                  # torso lean from vertical (0 = upright, 90 = flat)
    "shin": ("knee", "ankle"),                     # shin lean from vertical
    "head": ("hip", "shoulder"),                   # neck bend against the torso line (ear not gated)
    "load_offset": ("hip", "knee", "ankle"),       # wrist ahead of mid-foot / leg length (+ = in front)
    "load_abs": ("hip", "knee", "ankle", "wrist"),  # how far the wrist (the bar) is from over mid-foot, either way
    "stand": ("shoulder", "hip", "knee", "ankle"),  # the less straight of hip and knee (lockout)
    "hip_depth": ("hip", "knee"),                  # hip below knee / thigh length (0 = parallel, + = below)
    "heel_lift": ("heel", "toe"),                  # heel above toe / foot length
    "shoulder_ahead": ("shoulder", "wrist", "hip", "knee", "ankle"),  # shoulder ahead of the bar / leg length
    "elbow": ("shoulder", "elbow", "wrist"),       # shoulder-elbow-wrist angle (180 = locked out)
    "forearm": ("elbow", "wrist"),                 # forearm lean from vertical
    "bar_over_shoulder": ("shoulder", "elbow", "wrist"),  # wrist sideways from the shoulder / upper-arm length
    # Bench from any level camera: a straight arm pointing up looks full length from every angle.
    "bar_height": ("shoulder", "wrist"),           # wrist above the shoulder / arm length (about 1 = locked out)
    "elbow_flare": ("shoulder", "elbow"),          # front view: upper arm out from the body line, degrees
    "bar_tilt": ("wrist",),                        # front view, both arms: one wrist higher / arm length
}
# With both arms measured (bench from the front), the worse arm decides these; the rest are averaged.
# Elbow flare is averaged on purpose: with the phone a little off the foot end, the near arm reads
# too wide and the far arm too narrow by about the same amount, so the mean cancels it out.
WORSE_ARM = {"elbow": np.fmin, "forearm": np.fmax, "bar_over_shoulder": np.fmax}


def _angle(a, b, c):
    """Angle ABC in degrees, for arrays of 2D points (N, 2)."""
    ba, bc = a - b, c - b
    cos = np.sum(ba * bc, axis=1) / (np.linalg.norm(ba, axis=1) * np.linalg.norm(bc, axis=1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def _from_vertical(top, bottom):
    """Angle of the segment bottom->top away from straight up, degrees."""
    v = top - bottom
    return np.degrees(np.arctan2(np.abs(v[:, 0]), -v[:, 1]))


def _dist(a, b):
    return np.linalg.norm(a - b, axis=1)


def pick_side(track: PoseTrack, joints=DEFAULT_TRACK) -> dict:
    """Use the body side facing the camera (higher landmark visibility)."""
    vis = track.lm[:, :, 3]
    score = lambda side: np.nanmean(vis[:, [side[k] for k in joints]])
    return L if score(L) >= score(R) else R


def _smooth(x: np.ndarray, seg: np.ndarray, fps: float) -> np.ndarray:
    """Interpolate gaps and Savitzky-Golay smooth, never across a cut."""
    out = np.full_like(x, np.nan)
    for s in np.unique(seg):
        m = seg == s
        y = x[m].copy()
        ok = np.isfinite(y)
        if ok.sum() < 3:
            continue
        idx = np.arange(len(y))
        y = np.interp(idx, idx[ok], y[ok])
        win = min(len(y) - (1 - len(y) % 2), int(fps * 0.25) | 1)
        if win >= 5:
            y = savgol_filter(y, win, 2)
        out[m] = y
    return out


@dataclass
class Series:
    t: np.ndarray
    sig: dict                # signal name -> (N,) smoothed values, NaN where not trusted
    visible: np.ndarray      # bool: the lift's key joints confidently seen
    side: str

    def __getattr__(self, name):   # series.hip, series.torso, ... read the named signal
        sig = self.__dict__.get("sig")
        if sig is not None and name in sig:
            return sig[name]
        raise AttributeError(name)


def _robust_len(a, b) -> float:
    """A body segment's real length: its longest look over the clip (90th percentile, so a
    glitch can't set it). Arms point straight up at lockout, square to any level camera."""
    d = _dist(a, b)
    return float(np.nanpercentile(d, 90)) if np.isfinite(d).any() else float("nan")


def _raw_signals(P: dict) -> dict:
    """Every signal for one side of the body, before visibility gating and smoothing."""
    midfoot = (P["heel"] + P["toe"]) / 2
    facing = np.sign(np.nanmedian(P["toe"][:, 0] - P["heel"][:, 0])) or 1.0
    leg_len = _dist(P["hip"], P["knee"]) + _dist(P["knee"], P["ankle"])
    load = facing * (P["wrist"][:, 0] - midfoot[:, 0]) / (leg_len + 1e-9)
    hip = _angle(P["shoulder"], P["hip"], P["knee"])
    knee = _angle(P["hip"], P["knee"], P["ankle"])
    raw = {
        "hip": hip,
        "knee": knee,
        "torso": _from_vertical(P["shoulder"], P["hip"]),
        "shin": _from_vertical(P["knee"], P["ankle"]),
        # Neck bend: angle between the torso direction (hip->shoulder) and shoulder->ear.
        "head": 180 - _angle(P["hip"], P["shoulder"], P["ear"]),
        "load_offset": load,
        "load_abs": np.abs(load),
        "stand": np.fmin(hip, knee),
        "hip_depth": (P["hip"][:, 1] - P["knee"][:, 1]) / (_dist(P["hip"], P["knee"]) + 1e-9),
        "heel_lift": (P["toe"][:, 1] - P["heel"][:, 1]) / (_dist(P["toe"], P["heel"]) + 1e-9),
        "shoulder_ahead": facing * (P["shoulder"][:, 0] - P["wrist"][:, 0]) / (leg_len + 1e-9),
        "elbow": _angle(P["shoulder"], P["elbow"], P["wrist"]),
        "forearm": _from_vertical(P["wrist"], P["elbow"]),
        "bar_over_shoulder": np.abs(P["wrist"][:, 0] - P["shoulder"][:, 0]) / (_dist(P["shoulder"], P["elbow"]) + 1e-9),
    }
    arm = _robust_len(P["shoulder"], P["wrist"])
    raw["bar_height"] = (P["shoulder"][:, 1] - P["wrist"][:, 1]) / (arm + 1e-9)
    # Elbow flare seen from the foot end: the image shows the upper arm's sideways and up/down parts;
    # whatever length is missing points along the body, towards the camera. 90° = arms straight out.
    upper = _robust_len(P["shoulder"], P["elbow"])
    ux = (P["elbow"][:, 0] - P["shoulder"][:, 0]) / (upper + 1e-9)
    uy = (P["elbow"][:, 1] - P["shoulder"][:, 1]) / (upper + 1e-9)
    along = np.sqrt(np.clip(1 - ux ** 2 - uy ** 2, 0, None))
    raw["elbow_flare"] = np.degrees(np.arctan2(np.abs(ux), along))
    raw["bar_tilt"] = np.full(len(ux), np.nan)     # needs both arms: filled in by compute_series
    return raw


def _gated(raw: dict, V: dict, visible: np.ndarray, own: bool) -> dict:
    # "body": a frame counts only when the lift's key joints are all seen (the RDL's original rule).
    # "own": each signal needs only its own joints, so a plate hiding the shins doesn't blank the torso.
    out = {}
    for name, arr in raw.items():
        ok = visible.copy() if not own else np.ones(len(arr), bool)
        if own or name not in ("hip", "knee", "torso", "shin", "head", "load_offset"):
            for j in SIGNALS[name]:
                ok &= V[j]
        arr = arr.astype(float).copy()
        arr[~ok] = np.nan
        out[name] = arr
    return out


def compute_series(track: PoseTrack, cfg: dict | None = None) -> Series:
    """cfg "sides": "one" (default) measures the side facing the camera; "both" measures both arms
    (bench from the front) and keeps the worse arm for the checks in WORSE_ARM."""
    cfg = cfg or {}
    joints = tuple(cfg.get("track_joints", DEFAULT_TRACK))
    own = cfg.get("gate", "body") == "own"
    lm = track.lm

    def side(S):
        P = {k: lm[:, i, :2] for k, i in S.items()}
        V = {k: np.nan_to_num(lm[:, i, 3]) >= MIN_VISIBILITY for k, i in S.items()}
        visible = np.nan_to_num(np.nanmin(lm[:, [S[k] for k in joints], 3], axis=1)) >= MIN_VISIBILITY
        return P, V, visible, _gated(_raw_signals(P), V, visible, own)

    if cfg.get("sides") == "both":
        (PL, VL, visL, gl), (PR, VR, visR, gr) = side(L), side(R)
        visible = visL | visR
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore", RuntimeWarning)   # all-NaN frames: one arm hidden
            raw = {name: WORSE_ARM[name](gl[name], gr[name]) if name in WORSE_ARM
                   else np.nanmean(np.stack([gl[name], gr[name]]), axis=0) for name in gl}
            arm = np.nanmean([_robust_len(PL["shoulder"], PL["wrist"]), _robust_len(PR["shoulder"], PR["wrist"])])
            tilt = np.abs(PL["wrist"][:, 1] - PR["wrist"][:, 1]) / (arm + 1e-9)
        tilt[~(VL["wrist"] & VR["wrist"])] = np.nan
        raw["bar_tilt"] = tilt
        side_name = "both"
    else:
        S = pick_side(track, joints)
        _, _, visible, raw = side(S)
        side_name = "left" if S is L else "right"
    sig = {name: _smooth(arr, track.segment, track.fps) for name, arr in raw.items()}
    return Series(track.t_ms / 1000.0, sig, visible, side_name)


@dataclass
class Rep:
    index: int
    segment: int
    start_f: int
    mid_f: int                 # the turning point: the bottom (squat, RDL, bench) or the lockout (deadlift)
    end_f: int
    bottom_f: int              # where "bottom" checks are read
    top_f: int                 # where "top" checks are read
    lowering_s: float
    rising_s: float
    depth: float = float("nan")              # the lift's depth measure, for drift and the best rep
    values: dict = field(default_factory=dict)   # "metric@at" -> value

    def as_dict(self):
        d = {k: getattr(self, k) for k in ("index", "segment", "start_f", "mid_f", "end_f", "bottom_f", "top_f",
                                           "lowering_s", "rising_s", "depth")}
        d.update(self.values)
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()}


def needed_values(cfg: dict) -> set[tuple[str, str]]:
    """Every (metric, at) the lift's checks, table, and drift read."""
    out = {(c["metric"], c.get("at", c["phase"])) for c in cfg["checks"].values()}
    out |= {(c["metric"], c["at"]) for c in cfg.get("columns", [])}
    d = (cfg.get("drift") or {}).get("depth")
    if d:
        out.add((d["metric"], d["at"]))
    sn = cfg.get("style_note")
    if sn:
        out.add((sn["metric"], sn["at"]))
    return out


def value_key(metric: str, at: str) -> str:
    return f"{metric}@{at}"


def _read(s: Series, metric: str, at: str, frames: np.ndarray, bottom: int, top: int) -> float:
    a = s.sig[metric]
    if at == "bottom":
        return float(a[bottom])
    if at == "top":
        return float(a[top])
    seg = a[frames]
    if not np.isfinite(seg).any():
        return float("nan")
    return float(np.nanmax(seg) if at == "max" else np.nanmin(seg))


def find_reps(s: Series, track: PoseTrack, cfg: dict | None = None, min_hinge_deg: float | None = None) -> list[Rep]:
    """A rep = the lift's rep signal goes one way and back, within one continuous segment.

    "valley" lifts (RDL, squat, bench) go top -> bottom -> top; "peak" lifts (deadlift) start on
    the floor and go bottom -> lockout -> bottom, so they are counted by their lockouts.
    """
    cfg = cfg or {}
    rc = cfg.get("rep", {})
    signal, mode = rc.get("signal", "hip"), rc.get("mode", "valley")
    rng = min_hinge_deg if min_hinge_deg is not None else rc.get("min_range", 25.0)
    need = needed_values(cfg) if cfg.get("checks") else set()
    depth = (cfg.get("drift") or {}).get("depth")
    reps: list[Rep] = []
    fps = track.fps
    for seg in np.unique(track.segment):
        idx = np.where(track.segment == seg)[0]
        x = s.sig[signal][idx]
        if np.isfinite(x).sum() < fps * 0.8 or s.visible[idx].mean() < MIN_VISIBLE_FRACTION:
            continue
        if mode == "valley":
            h = np.nan_to_num(x, nan=np.nanmax(x))
            turns, _ = find_peaks(-h, prominence=rng, distance=max(1, int(fps * 0.6)))
        else:
            h = np.nan_to_num(x, nan=np.nanmin(x))
            turns, _ = find_peaks(h, prominence=rng, distance=max(1, int(fps * 0.6)))
        for v in turns:
            prev_v = turns[turns < v].max() if (turns < v).any() else 0
            next_v = turns[turns > v].min() if (turns > v).any() else len(h) - 1
            if mode == "valley":
                start = prev_v + int(np.argmax(h[prev_v:v + 1]))
                end = v + int(np.argmax(h[v:next_v + 1]))
                if h[start] - h[v] < rng or h[end] - h[v] < rng * 0.6:
                    continue
                bottom, top = v, end
            else:
                # The bar sits on the floor between pulls: the pull starts when it leaves the floor
                # (the last frame near the low point) and ends when it is back down (the first one).
                before, after = h[prev_v:v + 1], h[v:next_v + 1]
                near = lambda seg: seg <= seg.min() + 0.1 * (h[v] - seg.min())  # noqa: E731
                start = prev_v + int(np.where(near(before))[0][-1])
                end = v + int(np.where(near(after))[0][0])
                if h[v] - h[start] < rng:      # the last pull may end standing: only the lift itself must be clear
                    continue
                bottom, top = start, v
            gi = lambda k: int(idx[k])
            frames = idx[start:end + 1]
            values = {value_key(m, at): _read(s, m, at, frames, gi(bottom), gi(top)) for m, at in need}
            if mode == "valley":
                lowering, rising = s.t[gi(v)] - s.t[gi(start)], s.t[gi(end)] - s.t[gi(v)]
            else:
                rising, lowering = s.t[gi(v)] - s.t[gi(start)], s.t[gi(end)] - s.t[gi(v)]
            reps.append(Rep(
                index=len(reps) + 1, segment=int(seg),
                start_f=gi(start), mid_f=gi(v), end_f=gi(end), bottom_f=gi(bottom), top_f=gi(top),
                lowering_s=float(lowering), rising_s=float(rising),
                depth=values.get(value_key(depth["metric"], depth["at"]), float("nan")) if depth else float("nan"),
                values=values,
            ))
    return reps


def segment_snapshots(s: Series, track: PoseTrack, cfg: dict | None = None) -> list[dict]:
    """For edited clips (many short cuts): measure each segment at its deepest frame."""
    cfg = cfg or {}
    gate = cfg.get("judge_when", {"metric": "torso", "min": 30})
    rc = cfg.get("rep", {})
    need = needed_values(cfg) if cfg.get("checks") else set()
    out = []
    for seg in np.unique(track.segment):
        idx = np.where(track.segment == seg)[0]
        g = s.sig[gate["metric"]][idx]
        # If key joints are hidden for most of the segment (e.g. a barbell plate covering
        # the legs), MediaPipe is guessing: refuse to judge rather than show wrong verdicts.
        if not np.isfinite(g).any() or s.visible[idx].mean() < MIN_VISIBLE_FRACTION:
            out.append(dict(segment=int(seg), frame=int(idx[len(idx) // 2]), visible=False,
                            t_start=float(s.t[idx[0]]), t_end=float(s.t[idx[-1]])))
            continue
        k = int(idx[np.nanargmax(g) if "min" in gate else np.nanargmin(g)])   # deepest = furthest into the gate
        r = s.sig[rc.get("signal", "hip")][idx]
        top = int(idx[np.nanargmax(r)]) if np.isfinite(r).any() else k
        snap = dict(segment=int(seg), frame=k, visible=True,
                    t_start=round(float(s.t[idx[0]]), 2), t_end=round(float(s.t[idx[-1]]), 2))
        for m, at in need:
            snap[value_key(m, at)] = float(s.sig[m][top] if at == "top" else s.sig[m][k])
        out.append(snap)
    return out
