"""Video -> per-frame MediaPipe pose landmarks, with real timestamps and scene-cut detection."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "pose_landmarker_heavy.task"

# Mean absolute grayscale difference (0-255) between consecutive downscaled frames
# above which we treat the change as a hard cut in an edited video.
CUT_THRESHOLD = 28.0


@dataclass
class PoseTrack:
    width: int                      # analysed frame size (after crop)
    height: int
    fps: float
    t_ms: np.ndarray                # (N,) real timestamps
    lm: np.ndarray                  # (N, 33, 4) x_px, y_px, z, visibility; NaN when no person
    segment: np.ndarray             # (N,) segment id; increments at each detected cut
    crop: tuple[int, int, int, int]  # x, y, w, h in source pixels
    notes: list[str] = field(default_factory=list)

    @property
    def n_segments(self) -> int:
        return int(self.segment.max()) + 1 if len(self.segment) else 0


def _new_landmarker():
    opts = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    return vision.PoseLandmarker.create_from_options(opts)


def _parse_crop(crop: str | None, w: int, h: int) -> tuple[int, int, int, int]:
    """crop as 'x,y,w,h' fractions of the frame, e.g. '0,0.5,1,0.5' = bottom half."""
    if not crop:
        return 0, 0, w, h
    fx, fy, fw, fh = (float(v) for v in crop.split(","))
    return int(fx * w), int(fy * h), int(fw * w), int(fh * h)


def extract(video_path: str | Path, crop: str | None = None) -> PoseTrack:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cx, cy, cw, ch = _parse_crop(crop, src_w, src_h)

    times, lms, segs = [], [], []
    notes: list[str] = []
    landmarker = _new_landmarker()
    seg = 0
    prev_small = None
    last_ts = -1
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        # Real per-frame timestamp (phones often record variable frame rate).
        t = cap.get(cv2.CAP_PROP_POS_MSEC)
        if not np.isfinite(t) or (times and t <= times[-1]):
            t = idx * 1000.0 / fps  # fallback if the backend gives nothing useful
        frame = frame[cy:cy + ch, cx:cx + cw]

        small = cv2.cvtColor(cv2.resize(frame, (64, 112)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev_small is not None and float(np.mean(np.abs(small - prev_small))) > CUT_THRESHOLD:
            seg += 1
            landmarker.close()
            landmarker = _new_landmarker()  # don't let tracking carry over a hard cut
            last_ts = -1
        prev_small = small

        ts = int(t)
        if ts <= last_ts:
            ts = last_ts + 1
        last_ts = ts
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

        arr = np.full((33, 4), np.nan, dtype=np.float32)
        if res.pose_landmarks:
            for i, p in enumerate(res.pose_landmarks[0]):
                arr[i] = (p.x * cw, p.y * ch, p.z, p.visibility)
        times.append(t)
        lms.append(arr)
        segs.append(seg)
        idx += 1
    cap.release()
    landmarker.close()

    if seg > 0:
        notes.append(f"Detected {seg} hard cuts: this looks like an edited video, not one continuous set.")
    return PoseTrack(cw, ch, fps, np.array(times), np.stack(lms), np.array(segs), (cx, cy, cw, ch), notes)
