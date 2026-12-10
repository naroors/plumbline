"""Landmarks -> joint-angle time series -> reps with per-rep measurements."""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
from scipy.signal import find_peaks, savgol_filter

from .pose import PoseTrack

# MediaPipe landmark indices
L = dict(ear=7, shoulder=11, elbow=13, wrist=15, hip=23, knee=25, ankle=27, heel=29, toe=31)
R = dict(ear=8, shoulder=12, elbow=14, wrist=16, hip=24, knee=26, ankle=28, heel=30, toe=32)

MIN_VISIBILITY = 0.5          # per-joint confidence needed to trust a frame
MIN_VISIBLE_FRACTION = 0.6    # share of trusted frames needed to judge a segment


def _angle(a, b, c):
    """Angle ABC in degrees, for arrays of 2D points (N, 2)."""
    ba, bc = a - b, c - b
    cos = np.sum(ba * bc, axis=1) / (np.linalg.norm(ba, axis=1) * np.linalg.norm(bc, axis=1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def _from_vertical(top, bottom):
    """Angle of the segment bottom->top away from straight up, degrees."""
    v = top - bottom
    return np.degrees(np.arctan2(np.abs(v[:, 0]), -v[:, 1]))


def pick_side(track: PoseTrack) -> dict:
    """Use the body side facing the camera (higher landmark visibility)."""
    vis = track.lm[:, :, 3]
    score = lambda side: np.nanmean(vis[:, [side[k] for k in ("shoulder", "hip", "knee", "ankle")]])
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
    hip: np.ndarray          # shoulder-hip-knee angle (180 = standing tall)
    knee: np.ndarray         # hip-knee-ankle angle (180 = straight leg)
    torso: np.ndarray        # torso lean from vertical (0 = upright, 90 = flat back)
    shin: np.ndarray         # shin lean from vertical (0 = vertical shin)
    head: np.ndarray         # neck bend relative to the torso line
    load_offset: np.ndarray  # wrist ahead of mid-foot, as a fraction of leg length (+ = in front)
    visible: np.ndarray      # bool: key joints confidently seen
    side: str


def compute_series(track: PoseTrack) -> Series:
    S = pick_side(track)
    lm = track.lm
    P = {k: lm[:, i, :2] for k, i in S.items()}
    vis = np.nanmin(lm[:, [S[k] for k in ("shoulder", "hip", "knee", "ankle")], 3], axis=1)
    visible = np.nan_to_num(vis) >= MIN_VISIBILITY

    hip = _angle(P["shoulder"], P["hip"], P["knee"])
    knee = _angle(P["hip"], P["knee"], P["ankle"])
    torso = _from_vertical(P["shoulder"], P["hip"])
    shin = _from_vertical(P["knee"], P["ankle"])
    # Neck bend: angle between the torso direction (hip->shoulder) and shoulder->ear.
    head = 180 - _angle(P["hip"], P["shoulder"], P["ear"])

    midfoot = (P["heel"] + P["toe"]) / 2
    facing = np.sign(np.nanmedian(P["toe"][:, 0] - P["heel"][:, 0])) or 1.0
    leg_len = np.linalg.norm(P["hip"] - P["knee"], axis=1) + np.linalg.norm(P["knee"] - P["ankle"], axis=1)
    load = facing * (P["wrist"][:, 0] - midfoot[:, 0]) / (leg_len + 1e-9)

    for arr in (hip, knee, torso, shin, head, load):
        arr[~visible] = np.nan
    sm = lambda a: _smooth(a, track.segment, track.fps)
    return Series(track.t_ms / 1000.0, sm(hip), sm(knee), sm(torso), sm(shin), sm(head), sm(load),
                  visible, "left" if S is L else "right")


@dataclass
class Rep:
    index: int
    segment: int
    start_f: int
    bottom_f: int
    end_f: int
    lowering_s: float
    rising_s: float
    depth_torso_deg: float     # how far the torso hinged forward at the bottom
    bottom_hip_deg: float
    bottom_knee_deg: float
    bottom_shin_deg: float
    bottom_load_offset: float
    max_head_deg: float
    top_hip_deg: float         # lockout at the end of the rep

    def as_dict(self):
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def find_reps(s: Series, track: PoseTrack, min_hinge_deg: float = 25.0) -> list[Rep]:
    """A rep = hip angle goes down (hinge) and back up, within one continuous segment."""
    reps: list[Rep] = []
    fps = track.fps
    for seg in np.unique(track.segment):
        idx = np.where(track.segment == seg)[0]
        hip = s.hip[idx]
        if np.isfinite(hip).sum() < fps * 0.8 or s.visible[idx].mean() < MIN_VISIBLE_FRACTION:
            continue
        h = np.nan_to_num(hip, nan=np.nanmax(hip))
        valleys, _ = find_peaks(-h, prominence=min_hinge_deg, distance=max(1, int(fps * 0.6)))
        for v in valleys:
            prev_v = valleys[valleys < v].max() if (valleys < v).any() else 0
            next_v = valleys[valleys > v].min() if (valleys > v).any() else len(h) - 1
            start = prev_v + int(np.argmax(h[prev_v:v + 1]))
            end = v + int(np.argmax(h[v:next_v + 1]))
            if h[start] - h[v] < min_hinge_deg or h[end] - h[v] < min_hinge_deg * 0.6:
                continue
            gi = lambda k: int(idx[k])
            seg_head = s.head[idx[start:end + 1]]
            reps.append(Rep(
                index=len(reps) + 1, segment=int(seg),
                start_f=gi(start), bottom_f=gi(v), end_f=gi(end),
                lowering_s=float(s.t[gi(v)] - s.t[gi(start)]),
                rising_s=float(s.t[gi(end)] - s.t[gi(v)]),
                depth_torso_deg=float(s.torso[gi(v)]),
                bottom_hip_deg=float(s.hip[gi(v)]),
                bottom_knee_deg=float(s.knee[gi(v)]),
                bottom_shin_deg=float(s.shin[gi(v)]),
                bottom_load_offset=float(s.load_offset[gi(v)]),
                max_head_deg=float(np.nanmax(seg_head)) if np.isfinite(seg_head).any() else float("nan"),
                top_hip_deg=float(s.hip[gi(end)]),
            ))
    return reps


def segment_snapshots(s: Series, track: PoseTrack) -> list[dict]:
    """For edited clips (many short cuts): measure each segment at its deepest hinge frame."""
    out = []
    for seg in np.unique(track.segment):
        idx = np.where(track.segment == seg)[0]
        torso = s.torso[idx]
        # If key joints are hidden for most of the segment (e.g. a barbell plate covering
        # the legs), MediaPipe is guessing: refuse to judge rather than show wrong verdicts.
        if not np.isfinite(torso).any() or s.visible[idx].mean() < MIN_VISIBLE_FRACTION:
            out.append(dict(segment=int(seg), frame=int(idx[len(idx) // 2]), visible=False,
                            t_start=float(s.t[idx[0]]), t_end=float(s.t[idx[-1]])))
            continue
        k = int(idx[np.nanargmax(torso)])
        out.append(dict(
            segment=int(seg), frame=k, visible=True,
            t_start=round(float(s.t[idx[0]]), 2), t_end=round(float(s.t[idx[-1]]), 2),
            torso=float(s.torso[k]), hip=float(s.hip[k]), knee=float(s.knee[k]),
            shin=float(s.shin[k]), head=float(s.head[k]), load_offset=float(s.load_offset[k]),
            top_hip=float(np.nanmax(s.hip[idx])),
        ))
    return out
