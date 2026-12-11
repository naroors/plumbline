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

from plumbline import feedback, i18n, metrics, render, rules, view  # noqa: E402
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
    if cfg.get("views"):
        cfg = view.resolve(cfg, view.detect(track)["view"])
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


def bench_3d(p, yaw):
    """Bench seen by a level camera turned `yaw` degrees from the foot end (0 = front, 45, 90 = side).
    Body frame: x to the lifter's left, y up, z towards the feet. p: lift (0 = arms straight up,
    1 = the bottom), dip (elbows below shoulder level at the bottom, degrees), flare (upper arm out from
    the body line), grip (wrist outside the elbow, px), tilt (right hand lower, px)."""
    d, f = math.radians(p["dip"]), math.radians(p["flare"])
    a = p["lift"]
    out = {}
    for sign, side in ((1, "L"), (-1, "R")):
        sh = np.array([sign * 100.0, 0.0, 0.0])
        up = np.array([0.0, 1.0, 0.0])
        low = np.array([sign * math.cos(d) * math.sin(f), -math.sin(d), math.cos(d) * math.cos(f)])
        u = (1 - a) * up + a * low
        u /= np.linalg.norm(u)
        el = sh + UPPER * u
        fore = np.array([sign * p["grip"] / FORE, 1.0, 0.0])    # forearm points up; grip moves the wrist out
        wr = el + FORE * fore / np.linalg.norm(fore)
        if sign < 0:
            el, wr = el - [0, p["tilt"], 0], wr - [0, p["tilt"], 0]
        y = math.radians(yaw)
        proj = lambda q: np.array([500 + q[0] * math.cos(y) + q[2] * math.sin(y), 600 - q[1]])   # noqa: E731
        hip = np.array([sign * 90.0, 0.0, 450.0])
        pts = dict(shoulder=sh, elbow=el, wrist=wr, hip=hip, ear=np.array([sign * 60.0, 20.0, -100.0]),
                   knee=hip + [0, 150, 250], ankle=hip + [0, -300, 350], heel=hip + [0, -310, 330],
                   toe=hip + [0, -310, 420])
        for k, q in pts.items():
            out[(side, k)] = proj(q)
    return out


def make_bench_track(a, b, yaw, reps=4, move_s=2.0, hold_s=0.6):
    """Both arms visible (as from the foot end or at 45°), reps going a -> b -> a."""
    s = [0.0] * int(hold_s * FPS)
    for _ in range(reps):
        s += list((1 - np.cos(np.linspace(0, 2 * np.pi, int(move_s * FPS)))) / 2) + [0.0] * int(hold_s * FPS)
    lm = np.full((len(s), 33, 4), np.nan)
    for i, w in enumerate(s):
        p = {k: a[k] + w * (b[k] - a[k]) for k in a}
        for (side, k), xy in bench_3d(p, yaw).items():
            j = (L if side == "L" else R)[k]
            lm[i, j, :2], lm[i, j, 2], lm[i, j, 3] = xy, 0.0, 0.99
    return PoseTrack(width=1000, height=1000, fps=FPS, t_ms=np.arange(len(s)) * 1000.0 / FPS, lm=lm,
                     segment=np.zeros(len(s), int), crop=(0, 0, 1000, 1000))


# Top: arms straight up. Bottom: elbows 25° below the shoulders, flared 55°, forearms vertical.
B_TOP = dict(lift=0.0, dip=25.0, flare=55.0, grip=0.0, tilt=0.0)
B_BOTTOM = dict(B_TOP, lift=1.0)
BENCH_FAULTS = {   # view -> check -> (top, bottom)
    "front": {
        "depth": (None, dict(B_BOTTOM, dip=-15.0)),               # elbows stay above the shoulders
        "elbow_flare": (None, dict(B_BOTTOM, flare=88.0)),
        "grip_stack": (None, dict(B_BOTTOM, grip=90.0)),          # wrists well outside the elbows
        "bar_level": (None, dict(B_BOTTOM, tilt=70.0)),           # right hand drops lower
        "lockout": (dict(B_TOP, lift=0.35), None),               # stops short of straight arms
    },
    "angled": {
        "depth": (None, dict(B_BOTTOM, dip=-15.0)),
        "forearm_stack": (None, dict(B_BOTTOM, grip=130.0)),     # sideways looks shorter at 45°
        "lockout": (dict(B_TOP, lift=0.35), None),
    },
}


class BenchViews(unittest.TestCase):
    """The bench is filmed from the foot end or at 45°: the angle is found from the video and only
    that angle's checks run."""

    def test_the_camera_angle_is_detected(self):
        for yaw, want in ((0, "front"), (45, "angled"), (90, "side")):
            with self.subTest(yaw=yaw):
                self.assertEqual(view.detect(make_bench_track(B_TOP, B_BOTTOM, yaw))["view"], want)
        # The old side-on tracks (far arm hidden, drawn on top of the near one) still read as side.
        self.assertEqual(view.detect(make_track(bench_pose, BENCH_TOP, BENCH_BOTTOM))["view"], "side")

    def test_each_view_runs_only_its_own_checks(self):
        cfg = rules.load_exercise("bench")
        for v, spec in cfg["views"].items():
            with self.subTest(view=v):
                r = view.resolve(cfg, v)
                self.assertEqual(list(r["checks"]), spec["checks"])
                self.assertEqual([c["id"] for c in r["columns"]], spec["columns"])
                self.assertNotIn("views", r)
                for c in r["columns"]:
                    if "check" in c:
                        self.assertIn(c["check"], r["checks"], c["id"])
        self.assertNotIn("view", view.resolve({"checks": {}}, "front"))     # lifts without views are untouched

    def test_clean_sets_pass_from_the_front_and_at_45(self):
        for yaw in (0, 45):
            with self.subTest(yaw=yaw):
                cfg, series, reps, summary, faults = analyse("bench", make_bench_track(B_TOP, B_BOTTOM, yaw))
                self.assertEqual(len(reps), 4)
                self.assertEqual(summary["judged"], 4)
                self.assertEqual(faults, set(), f"{cfg['view']}: {faults} {reps[0].values}")
                self.assertEqual(series.side, "both" if yaw == 0 else series.side)

    def test_a_phone_a_little_off_the_foot_end_doesnt_invent_flare(self):
        # The near arm reads too wide and the far arm too narrow by the same amount: the average holds.
        for yaw in (15, 20, 30):
            with self.subTest(yaw=yaw):
                cfg, _, reps, _, faults = analyse("bench", make_bench_track(B_TOP, B_BOTTOM, yaw))
                self.assertEqual(cfg["view"], "front")
                self.assertEqual(faults, set())
                self.assertAlmostEqual(reps[0].values["elbow_flare@bottom"], 55.0, delta=2)

    def test_each_fault_is_flagged_only_where_it_can_be_seen(self):
        for v, yaw in (("front", 0), ("angled", 45)):
            for check, (a2, b2) in BENCH_FAULTS[v].items():
                with self.subTest(view=v, check=check):
                    cfg, _, reps, _, faults = analyse("bench", make_bench_track(a2 or B_TOP, b2 or B_BOTTOM, yaw))
                    self.assertEqual(cfg["view"], v)
                    self.assertEqual(len(reps), 4)
                    self.assertIn(check, faults, reps[0].values)

    def test_front_overlay_draws_both_arms(self):
        with tempfile.TemporaryDirectory() as tmp:
            track = make_bench_track(B_TOP, B_BOTTOM, 0, reps=3)
            cfg, series, reps, _, _ = analyse("bench", track)
            video = Path(tmp) / "front.mp4"
            w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (1000, 1000))
            for _ in range(len(track.t_ms)):
                w.write(np.zeros((1000, 1000, 3), np.uint8))
            w.release()
            out = Path(tmp) / "front_out.mp4"
            render.render(str(video), out, track, series, i18n.localize_exercise(cfg, "en"), reps, None,
                          ghost=rules.reference_rep(reps, cfg))
            cap = cv2.VideoCapture(str(out))
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, img = cap.read()
            cap.release()
            self.assertTrue(ok)
            # Arms straight up at the start: a line above each shoulder (x = 400 and x = 600).
            for x in (400, 600):
                self.assertGreater(img[420:560, x - 6:x + 6].max(), 100, x)


class ReportJson(unittest.TestCase):
    def test_lifts_without_a_depth_measure_still_reach_the_browser(self):
        # Bench and deadlift reps have no depth (NaN). The web server can't send NaN as JSON, so a
        # report holding one would never load: cli.json_safe turns it into null.
        from starlette.responses import JSONResponse
        import cli
        for lift, track in (("bench", make_bench_track(B_TOP, B_BOTTOM, 0)),
                            ("deadlift", make_track(standing_pose, DL_FLOOR, DL_TOP))):
            with self.subTest(lift=lift):
                _, _, reps, summary, _ = analyse(lift, track)
                detail = [r.as_dict() for r in reps]
                self.assertTrue(any(isinstance(d["depth"], float) and math.isnan(d["depth"]) for d in detail))
                with self.assertRaises(ValueError):
                    JSONResponse({"detail": detail})
                safe = cli.json_safe({"detail": detail, "summary": summary})
                JSONResponse(safe)
                self.assertIsNone(safe["detail"][0]["depth"])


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
