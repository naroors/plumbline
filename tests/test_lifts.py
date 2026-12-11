"""Every lift on generated stick-figure tracks: reps are counted, a clean set passes, and each fault
is flagged. This checks the plumbing (signals, rep finding, checks, overlay), not accuracy on real
video, which needs labelled clips of each lift."""
from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from plumbline import feedback, i18n, metrics, render, rules  # noqa: E402
from plumbline.metrics import L, R  # noqa: E402
from plumbline.pose import PoseTrack  # noqa: E402

FPS = 30
SHIN, THIGH, TORSO, UPPER, FORE = 200.0, 200.0, 250.0, 150.0, 140.0
ANKLE = np.array([500.0, 900.0])


def _seg(origin, length, deg):
    """End of a segment from origin, at deg from straight up (positive = towards +x)."""
    a = math.radians(deg)
    return origin + length * np.array([math.sin(a), -math.cos(a)])


def standing_pose(p):
    """p: shin, thigh, torso angles from vertical; hands either hang (deadlift) or hold a bar on the back (squat).
    leg: how long the legs look side-on (a sumo stance points them partly at the camera, so they look shorter)."""
    leg = p.get("leg", 1.0)
    knee = _seg(ANKLE, SHIN * leg, p["shin"])
    hip = _seg(knee, THIGH * leg, p["thigh"])
    sh = _seg(hip, TORSO, p["torso"])
    wrist = sh + np.array([0.0, 270.0]) if p.get("hands") == "hang" else sh + np.array([-10.0, 10.0])
    elbow = (sh + wrist) / 2 + np.array([-20.0, 0.0])
    heel_y = ANKLE[1] + 10 - p.get("heel", 0.0)
    return dict(ankle=ANKLE, knee=knee, hip=hip, shoulder=sh, wrist=wrist, elbow=elbow,
                ear=_seg(sh, 60, p["torso"] + p.get("neck", 0.0)),
                heel=np.array([480.0, heel_y]), toe=np.array([560.0, ANKLE[1] + 10]))


def bench_pose(p):
    """Lying on a bench: torso horizontal, the arm moves. upper/fore: angles from straight up."""
    sh = np.array([400.0, 600.0])
    elbow = _seg(sh, UPPER, p["upper"])
    return dict(shoulder=sh, elbow=elbow, wrist=_seg(elbow, FORE, p["fore"]), hip=np.array([700.0, 600.0]),
                ear=np.array([340.0, 600.0]), knee=np.array([880.0, 560.0]), ankle=np.array([900.0, 760.0]),
                heel=np.array([880.0, 770.0]), toe=np.array([960.0, 770.0]))


def make_track(pose_fn, a, b, reps=4, move_s=2.0, hold_s=0.6):
    """Reps that go a -> b -> a (a cosine), with a hold at a between them."""
    s = [0.0] * int(hold_s * FPS)
    for _ in range(reps):
        s += list((1 - np.cos(np.linspace(0, 2 * np.pi, int(move_s * FPS)))) / 2) + [0.0] * int(hold_s * FPS)
    n = len(s)
    lm = np.full((n, 33, 4), np.nan)
    for i, w in enumerate(s):
        pose = pose_fn({k: (a.get(k, 0.0) + w * (b.get(k, 0.0) - a.get(k, 0.0))) if k != "hands" else a[k]
                        for k in {**a, **b}})
        for side, vis in ((L, 0.99), (R, 0.2)):
            for k, idx in side.items():
                lm[i, idx, :2] = pose[k] + (0 if side is L else 3)
                lm[i, idx, 2], lm[i, idx, 3] = 0.0, vis
    return PoseTrack(width=1000, height=1000, fps=FPS, t_ms=np.arange(n) * 1000.0 / FPS, lm=lm,
                     segment=np.zeros(n, int), crop=(0, 0, 1000, 1000))


def analyse(lift, track):
    cfg = rules.load_exercise(lift)
    series = metrics.compute_series(track, cfg)
    reps = metrics.find_reps(series, track, cfg)
    results = [dict(id=r.index, checks=rules.evaluate_rep(cfg, r)) for r in reps]
    summary = feedback.summarize(cfg, results, "rep")
    return cfg, series, reps, summary, {f["check"] for f in summary["faults"]}


# Clean sets, and one change each that should trip exactly the named check.
SQUAT_TOP = dict(shin=0.0, thigh=0.0, torso=5.0)
SQUAT_BOTTOM = dict(shin=35.0, thigh=-95.0, torso=45.0)
DL_FLOOR = dict(shin=15.0, thigh=-50.0, torso=45.0, hands="hang")
DL_TOP = dict(shin=0.0, thigh=0.0, torso=0.0, hands="hang")
SUMO_FLOOR = dict(shin=5.0, thigh=-60.0, torso=35.0, leg=0.7, hands="hang")   # upright, legs foreshortened
SUMO_TOP = dict(shin=0.0, thigh=0.0, torso=0.0, leg=1.0, hands="hang")        # straight legs look full length
BENCH_TOP = dict(upper=0.0, fore=0.0)
BENCH_BOTTOM = dict(upper=95.0, fore=0.0)

CASES = {
    "squat": (standing_pose, SQUAT_TOP, SQUAT_BOTTOM, "valley", {
        "depth": (None, dict(SQUAT_BOTTOM, thigh=-60.0)),
        "heels_down": (None, dict(SQUAT_BOTTOM, heel=40.0)),
        "lockout": (dict(SQUAT_TOP, torso=35.0, thigh=-5.0), None),
    }),
    "deadlift": (standing_pose, DL_FLOOR, DL_TOP, "peak", {
        "hip_height": (dict(DL_FLOOR, shin=30.0, thigh=-90.0, torso=40.0), None),
        "lockout": (None, dict(DL_TOP, torso=30.0)),
        "head_neutral": (dict(DL_FLOOR, neck=-60.0), None),
    }),
    "sumo": (standing_pose, SUMO_FLOOR, SUMO_TOP, "peak", {
        "chest_up": (dict(SUMO_FLOOR, torso=65.0), None),
        "lockout": (None, dict(SUMO_TOP, torso=30.0)),
        "head_neutral": (dict(SUMO_FLOOR, neck=-60.0), None),
    }),
    "bench": (bench_pose, BENCH_TOP, BENCH_BOTTOM, "valley", {
        "touch": (None, dict(BENCH_BOTTOM, upper=55.0)),
        "forearm_vertical": (None, dict(upper=135.0, fore=40.0)),
        "lockout": (dict(upper=40.0, fore=0.0), None),           # arms stay bent 140° at the top
    }),
}


class Lifts(unittest.TestCase):
    def test_clean_sets_count_reps_and_pass(self):
        for lift, (fn, a, b, _, _) in CASES.items():
            with self.subTest(lift=lift):
                cfg, _, reps, summary, faults = analyse(lift, make_track(fn, a, b))
                self.assertEqual(len(reps), 4)
                self.assertEqual(summary["judged"], 4)
                self.assertEqual(faults, set(), f"{lift}: {faults}")

    def test_each_fault_is_flagged(self):
        for lift, (fn, a, b, _, faults_cases) in CASES.items():
            for check, (a2, b2) in faults_cases.items():
                with self.subTest(lift=lift, check=check):
                    _, _, reps, _, faults = analyse(lift, make_track(fn, a2 or a, b2 or b))
                    self.assertEqual(len(reps), 4)
                    self.assertIn(check, faults)

    def test_deadlift_counts_the_first_pull_from_the_floor(self):
        fn, a, b, _, _ = CASES["deadlift"]
        _, series, reps, _, _ = analyse("deadlift", make_track(fn, a, b, reps=3))
        self.assertEqual(len(reps), 3)
        first = reps[0]
        self.assertLess(first.bottom_f, first.top_f)          # starts on the floor, then locks out
        self.assertGreater(series.hip[first.top_f], 170)

    def test_drift_and_reference_work_for_every_lift(self):
        for lift, (fn, a, b, _, _) in CASES.items():
            with self.subTest(lift=lift):
                cfg, _, reps, _, _ = analyse(lift, make_track(fn, a, b))
                ref = rules.reference_rep(reps, cfg)
                self.assertIsNotNone(ref)
                d = rules.drift(cfg, reps)
                self.assertEqual(len(d), 4)
                self.assertFalse(any(x["flag_tempo"] for x in d))   # every rep has the same tempo

    def test_overlay_renders_for_every_lift(self):
        with tempfile.TemporaryDirectory() as tmp:
            for lift, (fn, a, b, _, _) in CASES.items():
                with self.subTest(lift=lift):
                    track = make_track(fn, a, b, reps=3)
                    cfg, series, reps, _, _ = analyse(lift, track)
                    video = Path(tmp) / f"{lift}.mp4"
                    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (1000, 1000))
                    for _ in range(len(track.t_ms)):
                        w.write(np.zeros((1000, 1000, 3), np.uint8))
                    w.release()
                    out = Path(tmp) / f"{lift}_out.mp4"
                    loc = i18n.localize_exercise(cfg, "pl")
                    render.render(str(video), out, track, series, loc, reps, None, lang="pl",
                                  ghost=rules.reference_rep(reps, cfg))
                    self.assertGreater(out.stat().st_size, 1000)


class DeadliftStyles(unittest.TestCase):
    """Conventional and sumo are separate lifts the user picks; the style note is a hint, never a fault."""

    def note(self, lift, a, b):
        cfg, _, reps, summary, faults = analyse(lift, make_track(standing_pose, a, b))
        return rules.style_note(cfg, reps), faults

    def test_clean_pulls_pass_their_own_style_without_a_note(self):
        self.assertEqual(self.note("deadlift", DL_FLOOR, DL_TOP), (None, set()))
        self.assertEqual(self.note("sumo", SUMO_FLOOR, SUMO_TOP), (None, set()))

    def test_upright_conventional_start_gets_a_sumo_note_but_no_fault(self):
        note, faults = self.note("deadlift", dict(DL_FLOOR, torso=20.0), DL_TOP)
        self.assertEqual(note["suggest"], "sumo")
        self.assertLess(note["value"], 30)
        self.assertNotIn("style", " ".join(faults))

    def test_sumo_skips_the_leg_angle_check_that_a_side_view_distorts(self):
        cfg = rules.load_exercise("sumo")
        self.assertFalse({c["metric"] for c in cfg["checks"].values()} & {"knee", "shin"})
        self.assertGreater(cfg["checks"]["bar_close"]["max"], rules.load_exercise("deadlift")["checks"]["bar_close"]["max"])

    def test_names_dont_hide_the_style(self):
        names = {rules.load_exercise(x)["name"] for x in ("deadlift", "sumo")}
        self.assertEqual(names, {"Conventional Deadlift", "Sumo Deadlift"})   # no "(...)": the page shows only the bracket part


class Configs(unittest.TestCase):
    """A mistyped metric or line name would silently give 'not measured': catch it here."""

    def test_every_name_in_every_lift_exists(self):
        for f in sorted((ROOT / "exercises").glob("*.yaml")):
            cfg = rules.load_exercise(f.stem)
            with self.subTest(lift=f.stem):
                signals = set(metrics.SIGNALS)
                self.assertIn(cfg.get("rep", {}).get("signal", "hip"), signals)
                if "judge_when" in cfg:
                    self.assertIn(cfg["judge_when"]["metric"], signals)
                ids = set(cfg["checks"])
                for cid, c in cfg["checks"].items():
                    self.assertIn(c["metric"], signals, cid)
                    self.assertIn(c["phase"], ("bottom", "top"), cid)
                    self.assertIn(c.get("at", c["phase"]), ("bottom", "top", "max", "min"), cid)
                    self.assertIn(c["line"], render.LINES, cid)
                    self.assertTrue("min" in c or "max" in c, cid)
                for c in cfg.get("columns", []):
                    self.assertIn(c["metric"], signals, c["id"])
                    if "check" in c:
                        self.assertIn(c["check"], ids, c["id"])
                    self.assertIn("pl", c.get("i18n", {}), c["id"])
                for line in cfg.get("lines", []):
                    self.assertIn(line, render.LINES)
                for r in cfg.get("readouts", []):
                    self.assertIn(r, render.READOUT_DEF)
                g = cfg.get("ghost", {})
                for j in [g.get("anchor", "ankle"), *g.get("chain", [])]:
                    self.assertIn(j, L)
                depth = (cfg.get("drift") or {}).get("depth")
                if depth:
                    self.assertIn(depth["metric"], signals)
                    self.assertIn("pl", depth.get("i18n", {}))
                self.assertIn((cfg.get("drift") or {}).get("tempo", "lowering"), ("lowering", "rising"))
                sn = cfg.get("style_note")
                if sn:
                    self.assertIn(sn["metric"], signals)
                    self.assertIn("pl", sn.get("i18n", {}))
                    self.assertTrue((ROOT / "exercises" / f"{sn['suggest']}.yaml").exists())
                self.assertIn("tuned", cfg)


if __name__ == "__main__":
    unittest.main()
