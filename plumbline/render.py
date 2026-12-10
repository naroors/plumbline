"""Draw the annotated overlay video in the same style as the web UI.

Lines: green = check passes, red = fix this, grey = not judged at this moment.
Angle readouts: small dark tags in a monospace font with a joint arc drawn at the joint.
Footer: rep, tempo, the one fix, and the key angles.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .metrics import L, R
from .rules import evaluate_rep, frame_line_status

# Palette shared with web/styles.css (RGB here, converted to BGR for OpenCV).
RGB = dict(
    deep=(15, 15, 16), text=(237, 237, 237), text2=(161, 161, 166), muted=(133, 133, 139),
    good=(76, 195, 138), bad=(229, 72, 77), bad_text=(240, 138, 141), idle=(150, 150, 156),
)
BGR = {k: (b, g, r) for k, (r, g, b) in RGB.items()}

LINES = {  # overlay line name -> (from, to) landmark keys
    "torso": ("hip", "shoulder"),
    "neck": ("shoulder", "ear"),
    "thigh": ("hip", "knee"),
    "shin": ("knee", "ankle"),
    "arm": ("shoulder", "wrist"),
    "foot": ("heel", "toe"),
}
# Angle readouts: joint, the two neighbours that form the angle, label, and the line whose check it feeds.
READOUTS = (("hip", "shoulder", "knee", "Hip", "torso"), ("knee", "hip", "ankle", "Knee", "thigh"))

FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/System/Library/Fonts"), Path("/usr/share/fonts/truetype")]
MONO_FILES = ["GeistMono-Regular.ttf", "CascadiaMono.ttf", "consola.ttf", "Menlo.ttc", "dejavu/DejaVuSansMono.ttf"]
SANS_FILES = ["Geist-Medium.ttf", "seguisb.ttf", "segoeui.ttf", "SFNS.ttf", "dejavu/DejaVuSans.ttf"]


@lru_cache(maxsize=None)
def _font(kind: str, size: int):
    for name in (MONO_FILES if kind == "mono" else SANS_FILES):
        for d in [Path(__file__).resolve().parent.parent / "fonts", *FONT_DIRS]:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size)


def _ok(p) -> bool:
    return p is not None and np.isfinite(p).all()


def _ipt(p):
    return int(round(p[0])), int(round(p[1]))


def _arc(img, center, a, b, radius, color, thick):
    """Draw the small arc between rays center->a and center->b (the joint-arc signature)."""
    ang_a = math.degrees(math.atan2(a[1] - center[1], a[0] - center[0]))
    ang_b = math.degrees(math.atan2(b[1] - center[1], b[0] - center[0]))
    d = (ang_b - ang_a + 360) % 360
    start, end = (ang_a, ang_a + d) if d <= 180 else (ang_b, ang_b + (360 - d))
    cv2.ellipse(img, _ipt(center), (radius, radius), 0, start, end, color, thick, cv2.LINE_AA)


def _blend_rect(img, x0, y0, x1, y1, color, alpha):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 <= x0 or y1 <= y0:
        return
    roi = img[y0:y1, x0:x1]
    roi[:] = (roi * (1 - alpha) + np.array(color) * alpha).astype(np.uint8)


def render(video_path, out_path, track, series, cfg, reps, seg_verdicts=None):
    S = L if series.side == "left" else R
    cap = cv2.VideoCapture(str(video_path))
    cx, cy, cw, ch = track.crop
    cw -= cw % 2

    # Sizes scale with the frame so narrow phone panels and wide videos both read well.
    base = min(cw, ch)
    thick = max(2, round(base / 160))
    dot_r = thick + 2
    tag_px = int(np.clip(round(cw * 0.034), 12, 26))
    foot_px = int(np.clip(round(cw * 0.04), 12, 30))
    small_px = max(11, round(foot_px * 0.82))
    pad = max(8, round(foot_px * 0.7))
    row = round(foot_px * 1.6)
    footer_h = pad * 2 + row * 3 + round(small_px * 1.5)
    footer_h += (ch + footer_h) % 2  # H.264 / yuv420p needs even dimensions

    tmp = Path(out_path).with_suffix(".raw.mp4")
    writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), track.fps, (cw, ch + footer_h))

    rep_results = {r.index: evaluate_rep(cfg, r) for r in reps}
    rep_of_frame = {f: r for r in reps for f in range(r.start_f, r.end_f + 1)}
    short = {cid: c.get("short", c["label"]) for cid, c in cfg["checks"].items()}

    mono, sans, small = _font("mono", tag_px), _font("sans", foot_px), _font("mono", small_px)

    i = 0
    while True:
        ok, frame = cap.read()
        if not ok or i >= len(track.t_ms):
            break
        img = frame[cy:cy + ch, cx:cx + cw].copy()
        pts = {k: track.lm[i, idx, :2] for k, idx in S.items()}
        status = frame_line_status(cfg, series, i) if series.visible[i] else {}

        # 1. Lines, each with a dark underlay so they hold up on bright gym backgrounds.
        drawn = []
        for name, (a, b) in LINES.items():
            pa, pb = pts[a], pts[b]
            if not (_ok(pa) and _ok(pb)):
                continue
            st = status.get(name)
            col = BGR["idle"] if st is None else (BGR["good"] if st else BGR["bad"])
            drawn.append((name, pa, pb, col))
            cv2.line(img, _ipt(pa), _ipt(pb), BGR["deep"], thick + 3, cv2.LINE_AA)
        for name, pa, pb, col in drawn:
            cv2.line(img, _ipt(pa), _ipt(pb), col, thick, cv2.LINE_AA)

        # 2. Joint arcs (signature) at hip and knee.
        arc_r = max(10, round(base / 28))
        for joint, n1, n2, _, _ in READOUTS:
            if _ok(pts[joint]) and _ok(pts[n1]) and _ok(pts[n2]):
                _arc(img, pts[joint], pts[n1], pts[n2], arc_r, BGR["text"], max(1, thick // 2))

        # 3. Joint dots: off-white with a dark ring.
        for k in ("shoulder", "hip", "knee", "ankle", "wrist", "ear"):
            if _ok(pts[k]):
                cv2.circle(img, _ipt(pts[k]), dot_r + 1, BGR["deep"], -1, cv2.LINE_AA)
                cv2.circle(img, _ipt(pts[k]), dot_r - 1, BGR["text"], -1, cv2.LINE_AA)

        # 4. Readout tags: translucent dark boxes drawn now, text drawn with PIL below.
        tags = []
        for joint, _, _, label, line in READOUTS:
            val = series.hip[i] if joint == "hip" else series.knee[i]
            p = pts[joint]
            if not (_ok(p) and np.isfinite(val)):
                continue
            text = f"{label} {val:.0f}°"
            tw = int(mono.getlength(text))
            bw, bh = tw + tag_px, round(tag_px * 1.7)
            x0 = int(p[0]) + arc_r + 6
            if x0 + bw > cw - 4:                      # flip to the left side near the edge
                x0 = int(p[0]) - 2 * arc_r - 8 - bw
            y0 = int(p[1]) - bh // 2
            bad = status.get(line) is False
            _blend_rect(img, x0, y0, x0 + bw, y0 + bh, BGR["deep"], 0.85)
            cv2.rectangle(img, (x0, y0), (x0 + bw - 1, y0 + bh - 1),
                          BGR["bad"] if bad else (58, 58, 60), 1, cv2.LINE_AA)
            tags.append((x0 + tag_px // 2, y0 + bh // 2, text, RGB["bad_text"] if bad else RGB["text"]))

        # 5. Footer content.
        title, meta, verdict, vcol, detail = "", "", "", RGB["muted"], ""
        r = rep_of_frame.get(i)
        if reps:
            done = sum(1 for x in reps if x.end_f <= i)
            title = f"Rep {r.index if r else max(done, 0)} of {len(reps)}"
            if r:
                meta = f"down {r.lowering_s:.1f}s · up {r.rising_s:.1f}s"
                bad = [short[c] for c, v in rep_results[r.index].items() if v["passed"] is False]
                verdict, vcol = (f"Fix: {bad[0].lower()}", RGB["bad"]) if bad else ("Rep looks good", RGB["good"])
                detail = f"hinge {r.depth_torso_deg:.0f}° · lockout {r.top_hip_deg:.0f}°"
            else:
                verdict = "Between reps"
        elif seg_verdicts is not None:
            seg = int(track.segment[i])
            title = f"Part {seg + 1} of {track.n_segments}"
            sv = seg_verdicts.get(seg)
            if sv:
                bad = [short.get(cid, c["label"]) for cid, c in sv.items() if c["passed"] is False]
                if bad:
                    verdict, vcol = f"Fix: {bad[0].lower()}", RGB["bad"]
                elif any(c["passed"] for c in sv.values()):
                    verdict, vcol = "Looks good", RGB["good"]
                else:
                    verdict = "Can't judge: no clear hinge seen"
        if not series.visible[i]:
            verdict, vcol = "Body not clearly visible", RGB["muted"]
        if not detail and np.isfinite(series.torso[i]):
            detail = f"torso {series.torso[i]:.0f}° from vertical"

        canvas = np.empty((ch + footer_h, cw, 3), np.uint8)
        canvas[:ch] = img
        canvas[ch:] = BGR["deep"]
        canvas[ch:ch + 1] = (40, 40, 42)  # hairline

        # 6. All text in one PIL pass (real fonts, the ° sign, antialiasing).
        pil = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(pil)
        for x, y, text, col in tags:
            d.text((x, y), text, font=mono, fill=col, anchor="lm")
        y = ch + pad + row // 2
        d.text((pad, y), title, font=sans, fill=RGB["text"], anchor="lm")
        if meta:
            d.text((pad + int(sans.getlength(title)) + pad, y), meta, font=small, fill=RGB["muted"], anchor="lm")
        y += row
        if verdict:
            dr = max(3, foot_px // 4)
            d.ellipse((pad, y - dr, pad + 2 * dr, y + dr), fill=vcol)
            d.text((pad + 2 * dr + dr * 2, y), verdict, font=sans,
                   fill=RGB["text"] if vcol != RGB["muted"] else RGB["text2"], anchor="lm")
        y += row
        if detail:
            d.text((pad, y), detail, font=small, fill=RGB["text2"], anchor="lm")
        y += round(row * 0.5 + small_px * 0.9)
        d.text((pad, y), "green good · red fix · grey not judged", font=small, fill=RGB["muted"], anchor="lm")

        writer.write(cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR))
        i += 1
    cap.release()
    writer.release()

    # Re-encode to H.264 so it plays everywhere (browsers, phones).
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(out_path)], check=True)
        tmp.unlink(missing_ok=True)
    else:
        tmp.replace(out_path)
    return out_path
