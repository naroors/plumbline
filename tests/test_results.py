"""Worst rep, reference rep and ghost phase matching: pure logic, no video needed."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

import cli  # noqa: E402
from plumbline import render, rules  # noqa: E402


def rep(i, depth=40.0, start=0, bottom=10, end=20):
    return SimpleNamespace(index=i, depth=depth, start_f=start, bottom_f=bottom, end_f=end,
                           lowering_s=1.0)


def res(i, *failed):
    return dict(id=i, checks={c: dict(passed=c not in failed) for c in ("a", "b", "c")})


class WorstRep(unittest.TestCase):
    track = SimpleNamespace(t_ms=np.arange(0, 2000, 10.0))

    def test_most_failed_checks_wins_earliest_on_tie(self):
        reps = [rep(1, bottom=5), rep(2, bottom=15), rep(3, bottom=25)]
        w = cli.worst_rep(reps, [res(1, "a"), res(2, "a", "b"), res(3, "b", "c")], self.track)
        self.assertEqual((w["rep"], w["frame"], w["time_s"], w["checks"]), (2, 15, 0.15, ["a", "b"]))

    def test_tie_goes_to_the_bigger_miss(self):
        cfg = {"checks": {"a": {"max": 15}}}
        r1 = dict(id=1, checks={"a": dict(passed=False, value=17)})
        r2 = dict(id=2, checks={"a": dict(passed=False, value=27)})
        w = cli.worst_rep([rep(1), rep(2)], [r1, r2], self.track, cfg)
        self.assertEqual(w["rep"], 2)

    def test_no_failures_no_worst(self):
        self.assertIsNone(cli.worst_rep([rep(1)], [res(1)], self.track))


class Reference(unittest.TestCase):
    def test_deepest_of_first_three(self):
        reps = [rep(1, 30), rep(2, 45), rep(3, 40), rep(4, 60)]
        self.assertEqual(rules.reference_rep(reps).index, 2)

    def test_needs_three_reps(self):
        self.assertIsNone(rules.reference_rep([rep(1), rep(2)]))


class GhostPhase(unittest.TestCase):
    def test_lowering_and_rising_are_matched_separately(self):
        cur = rep(5, start=100, bottom=110, end=140)      # fast down, slow up
        ref = rep(1, start=0, bottom=40, end=50)          # slow down, fast up
        self.assertEqual(render._ghost_frame(cur, ref, 100), 0)
        self.assertEqual(render._ghost_frame(cur, ref, 105), 20)
        self.assertEqual(render._ghost_frame(cur, ref, 110), 40)
        self.assertEqual(render._ghost_frame(cur, ref, 125), 45)
        self.assertEqual(render._ghost_frame(cur, ref, 140), 50)

    def test_match_by_hinge_not_time(self):
        # current rep pauses upright for 6 frames, then hinges; the reference hinges right away
        torso = np.zeros(60)
        torso[0:11] = np.linspace(0, 60, 11)                   # ref: frames 0-10 lowering
        torso[10:21] = np.linspace(60, 0, 11)                  # ref: 10-20 rising
        torso[30:37] = 0                                       # current: pause 30-36
        torso[36:41] = np.linspace(0, 60, 5)                   # current: 36-40 lowering
        torso[40:51] = np.linspace(60, 0, 11)
        cur, ref = rep(2, start=30, bottom=40, end=50), rep(1, start=0, bottom=10, end=20)
        self.assertEqual(render._ghost_frame(cur, ref, 34, torso), 0)    # still upright: ghost upright too
        self.assertEqual(render._ghost_frame(cur, ref, 38, torso), 5)    # half way down
        self.assertEqual(render._ghost_frame(cur, ref, 40, torso), 10)   # bottom


if __name__ == "__main__":
    unittest.main()
