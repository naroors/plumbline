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

from . import i18n
from .metrics import L, R
from .rules import evaluate_rep, frame_line_status

# Palette shared with web/styles.css (RGB here, converted to BGR for OpenCV).
RGB = dict(
    deep=(15, 15, 16), text=(237, 237, 237), text2=(161, 161, 166), muted=(133, 133, 139),
    good=(76, 195, 138), bad=(229, 72, 77), bad_text=(240, 138, 141), idle=(150, 150, 156), ghost=(110, 160, 240),
)
BGR = {k: (b, g, r) for k, (r, g, b) in RGB.items()}

LINES = {  # overlay line name -> (from, to) landmark keys
    "torso": ("hip", "shoulder"),
    "neck": ("shoulder", "ear"),
    "thigh": ("hip", "knee"),
    "shin": ("knee", "ankle"),
    "arm": ("shoulder", "wrist"),
    "upper_arm": ("shoulder", "elbow"),
    "forearm": ("elbow", "wrist"),
    "foot": ("heel", "toe"),
}
DEFAULT_LINES = ["torso", "neck", "thigh", "shin", "arm", "foot"]
# Angle readouts: joint, the two neighbours that form the angle, label, and the line whose check it feeds.
READOUT_DEF = {
    "hip": ("hip", "shoulder", "knee", "ov_hip", "torso"),
    "knee": ("knee", "hip", "ankle", "ov_knee", "thigh"),
    "elbow": ("elbow", "shoulder", "wrist", "ov_elbow", "upper_arm"),
}
READOUTS = (READOUT_DEF["hip"], READOUT_DEF["knee"])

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


def _ghost_frame(r, ref, i: int, torso=None) -> int:
    """The frame of the reference rep at the same point of the movement as frame i of rep r.

    With the rep signal (e.g. hip angle), match by how far the movement has gone (0 at the start,
    1 at the turning point), so a pause at the top doesn't put the ghost ahead. Without it, match
    by time. The two halves of the rep are matched separately."""
    mid, rmid = getattr(r, "mid_f", r.bottom_f), getattr(ref, "mid_f", ref.bottom_f)
    if torso is not None:
        down = i <= mid
        a, b = (r.start_f, mid) if down else (r.end_f, mid)
        ra, rb = (ref.start_f, rmid) if down else (ref.end_f, rmid)
        span, rspan = torso[b] - torso[a], torso[rb] - torso[ra]
        if np.isfinite([torso[i], span, rspan]).all() and abs(span) > 1 and abs(rspan) > 1:
            p = float(np.clip((torso[i] - torso[a]) / span, 0, 1))
            frames = np.arange(min(ra, rb), max(ra, rb) + 1)
            rp = np.clip((torso[frames] - torso[ra]) / rspan, 0, 1)
            if np.isfinite(rp).any():
                return int(frames[np.nanargmin(np.abs(rp - p))])
    if i <= mid:
        p = (i - r.start_f) / max(1, mid - r.start_f)
        return int(round(ref.start_f + p * (rmid - ref.start_f)))
    p = (i - mid) / max(1, r.end_f - mid)
    return int(round(rmid + p * (ref.end_f - rmid)))


def _chain_len(p, chain) -> float:
    return float(sum(np.linalg.norm(p[a] - p[b]) for a, b in zip(chain, chain[1:])))


def _ghost_points(track, S, pts, r, ref, i, torso=None, anchor="ankle", chain=("hip", "knee", "ankle")):
    """Reference-rep landmarks moved onto the current body: same anchor joint (the ankle, or the
    shoulder on the bench), scaled so the chain of limbs (the leg, or the arm) is the same length."""
    j = _ghost_frame(r, ref, i, torso)
    g = {k: track.lm[j, idx, :2] for k, idx in S.items()}
    if not all(_ok(g[k]) and _ok(pts[k]) for k in (anchor, *chain)):
        return None
    lg = _chain_len(g, chain)
    if lg < 1:
        return None
    scale = _chain_len(pts, chain) / lg
    return {k: (pts[anchor] + (v - g[anchor]) * scale) if _ok(v) else None for k, v in g.items()}


def render(video_path, out_path, track, series, cfg, reps, seg_verdicts=None, lang="en", ghost=None):
    T = lambda key, **kw: i18n.msg(lang, key, **kw)  # noqa: E731  overlay text in the user's language
    S = L if series.side == "left" else R
    both = series.side == "both"      # bench from the front: draw both arms (S = right, L = the other)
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
    lines = {k: LINES[k] for k in cfg.get("lines", DEFAULT_LINES)}
    readouts = [READOUT_DEF[k] for k in cfg.get("readouts", ["hip", "knee"])]
    gcfg = cfg.get("ghost", {})
    g_anchor, g_chain = gcfg.get("anchor", "ankle"), tuple(gcfg.get("chain", ("hip", "knee", "ankle")))
    rep_sig = series.sig[gcfg.get("match", cfg.get("rep", {}).get("signal", "hip"))]
    footer_cols = [c for c in cfg.get("columns", []) if c.get("footer")]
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
        bodies = [pts, {k: track.lm[i, idx, :2] for k, idx in L.items()}] if both else [pts]
        status = frame_line_status(cfg, series, i) if series.visible[i] else {}
        r = rep_of_frame.get(i)

        # 0. Ghost: your best rep, translucent blue, under everything else.
        ghost_on = False
        if ghost is not None and r is not None and r.index != ghost.index and series.visible[i]:
            gp = _ghost_points(track, S, pts, r, ghost, i, rep_sig, g_anchor, g_chain)
            if gp:
                layer = img.copy()
                for a, b in lines.values():
                    if _ok(gp[a]) and _ok(gp[b]):
                        cv2.line(layer, _ipt(gp[a]), _ipt(gp[b]), BGR["ghost"], thick + 2, cv2.LINE_AA)
                for k in ("shoulder", "hip", "knee", "ankle", "wrist", "ear"):
                    if _ok(gp[k]):
                        cv2.circle(layer, _ipt(gp[k]), dot_r, BGR["ghost"], -1, cv2.LINE_AA)
                cv2.addWeighted(layer, 0.5, img, 0.5, 0, img)
                ghost_on = True

        # 1. Lines, each with a dark underlay so they hold up on bright gym backgrounds.
        drawn = []
        for (name, (a, b)), body in ((ln, body) for body in bodies for ln in lines.items()):
            pa, pb = body[a], body[b]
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
        for joint, n1, n2, _, _ in readouts:
            if _ok(pts[joint]) and _ok(pts[n1]) and _ok(pts[n2]):
                _arc(img, pts[joint], pts[n1], pts[n2], arc_r, BGR["text"], max(1, thick // 2))

        # 3. Joint dots: off-white with a dark ring.
        for body in bodies:
            for k in ("shoulder", "hip", "knee", "ankle", "wrist", "ear"):
                if _ok(body[k]):
                    cv2.circle(img, _ipt(body[k]), dot_r + 1, BGR["deep"], -1, cv2.LINE_AA)
                    cv2.circle(img, _ipt(body[k]), dot_r - 1, BGR["text"], -1, cv2.LINE_AA)

        # 4. Readout tags: translucent dark boxes drawn now, text drawn with PIL below.
        tags = []
        for joint, _, _, label, line in readouts:
            val = series.sig[joint][i]
            p = pts[joint]
            if not (_ok(p) and np.isfinite(val)):
                continue
            text = f"{T(label)} {val:.0f}°"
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

        if ghost_on:   # say what the blue figure is, top-left
            text = T("ov_ghost", n=ghost.index)
            bw, bh = int(mono.getlength(text)) + tag_px, round(tag_px * 1.7)
            _blend_rect(img, pad, pad, pad + bw, pad + bh, BGR["deep"], 0.85)
            cv2.rectangle(img, (pad, pad), (pad + bw - 1, pad + bh - 1), BGR["ghost"], 1, cv2.LINE_AA)
            tags.append((pad + tag_px // 2, pad + bh // 2, text, RGB["ghost"]))

        # 5. Footer content.
        title, meta, verdict, vcol, detail = "", "", "", RGB["muted"], ""
        if reps:
            done = sum(1 for x in reps if x.end_f <= i)
            title = T("ov_rep", i=r.index if r else max(done, 1), n=len(reps))
            if r:
                meta = T("ov_tempo", d=r.lowering_s, u=r.rising_s)
                bad = [short[c] for c, v in rep_results[r.index].items() if v["passed"] is False]
                verdict, vcol = (T("ov_fix", what=bad[0].lower()), RGB["bad"]) if bad else (T("ov_rep_good"), RGB["good"])
                detail = " · ".join(f"{c['label'].lower()} {r.values.get(c['metric'] + '@' + c['at'], float('nan')):.0f}{c.get('unit', '°')}"
                                    for c in footer_cols)
            else:
                verdict = T("ov_between")
        elif seg_verdicts is not None:
            seg = int(track.segment[i])
            title = T("ov_part", i=seg + 1, n=track.n_segments)
            sv = seg_verdicts.get(seg)
            if sv:
                bad = [short.get(cid, c["label"]) for cid, c in sv.items() if c["passed"] is False]
                if bad:
                    verdict, vcol = T("ov_fix", what=bad[0].lower()), RGB["bad"]
                elif any(c["passed"] for c in sv.values()):
                    verdict, vcol = T("ov_good"), RGB["good"]
                else:
                    verdict = T("ov_cant")
        if not series.visible[i]:
            verdict, vcol = T("ov_hidden"), RGB["muted"]
        if not detail and cfg.get("show_torso", True) and np.isfinite(series.torso[i]):
            detail = T("ov_torso", t=series.torso[i])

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
        d.text((pad, y), T("ov_legend"), font=small, fill=RGB["muted"], anchor="lm")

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
