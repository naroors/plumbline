"""Coach chat: what the AI is sent, what is kept, and how failures come back. OpenRouter is faked."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402

import server  # noqa: E402
from plumbline import coach, i18n, rules, settings  # noqa: E402

FAKE_KEY = "sk-or-test-NOTREAL-1234"

# A set saved before lifts were stored (the format of every set already on disk), with a local video path.
OLD_REPORT = {
    "video": r"C:\Users\someone\Documents\Plumbline\plumbline\uploads\x\input.mp4",
    "exercise": "Romanian Deadlift (RDL)", "side_analyzed": "left", "notes": [], "mode": "reps",
    "person_found_pct": 98.0,
    "results": [{"id": i, "checks": {
        "shin_vertical": {"passed": i != 2, "value": 12.0 if i != 2 else 22.6, "label": "Shins stay vertical"},
        "head_neutral": {"passed": None, "value": None, "label": "Neck in line with back"}}} for i in (1, 2, 3)],
    "detail": [{"index": i, "segment": 0, "start_f": 10 * i, "bottom_f": 10 * i + 5, "end_f": 10 * i + 9,
                "lowering_s": 1.5, "rising_s": 1.0, "depth_torso_deg": 60.0} for i in (1, 2, 3)],
    "drift": [{"rep": 1, "depth_loss_deg": 0.0, "lowering_change_pct": 0.0, "flag_depth": False, "flag_tempo": False}],
    "summary": {"exercise": "Romanian Deadlift (RDL)", "unit": "rep", "total": 3, "judged": 3,
                "faults": [{"check": "shin_vertical", "label": "Shins stay vertical", "where": [2],
                            "fault": "Shins tip forward.", "cue": "Keep your shins vertical."}]},
    "feedback": "x", "feedback_source": "template",
    "checks_config": {"shin_vertical": {"label": "Shins stay vertical", "metric": "shin", "phase": "bottom", "max": 15,
                                        "cue": "Keep your shins vertical."},
                      "head_neutral": {"label": "Neck in line with back", "metric": "head", "phase": "bottom", "max": 35}},
}


class FakeResp:
    def __init__(self, status=200, content="Coach reply.", finish="stop"):
        self.status_code, self._content, self._finish = status, content, finish
        self.text = json.dumps({"error": "x"})

    def json(self):
        return {"choices": [{"message": {"content": self._content}, "finish_reason": self._finish}]}


class Context(unittest.TestCase):
    def test_old_report_keeps_the_findings_and_drops_the_path(self):
        ctx = coach.context(OLD_REPORT)
        sent = json.dumps(ctx)
        self.assertNotIn("Users", sent)
        self.assertNotIn("input.mp4", sent)
        self.assertEqual(ctx["faults"][0]["where"], [2])
        sv = ctx["checks"]["shin_vertical"]
        self.assertEqual((sv["max"], sv["reps_failed"], sv["values"]["2"]), (15, [2], 22.6))
        self.assertEqual(ctx["checks"]["head_neutral"]["reps_not_judged"], [1, 2, 3])
        self.assertTrue(ctx["tuned"])                      # old sets are RDL sets
        self.assertIn("rounded or arched back (no points along the spine)", ctx["not_measurable"])
        self.assertEqual(ctx["reps"][0], {"index": 1, "lowering_s": 1.5, "rising_s": 1.0, "segment": 0})

    def test_new_lift_says_untuned_and_uses_the_chat_language(self):
        rep = dict(OLD_REPORT, lift="squat", tuned=False, exercise="Back Squat",
                   checks_config={"depth": {"label": "Hips reach knee height", "metric": "hip_depth", "phase": "bottom",
                                            "min": -0.1, "unit": ""}},
                   results=[{"id": 1, "checks": {"depth": {"passed": False, "value": -0.36}}}])
        ctx = coach.context(rep, i18n.localize_exercise(rules.load_exercise("squat"), "pl"))
        self.assertFalse(ctx["tuned"])
        self.assertEqual(ctx["lift"], "Przysiad ze sztangą")
        self.assertEqual(ctx["checks"]["depth"]["label"], "Biodra na wysokość kolan")
        self.assertEqual(ctx["checks"]["depth"]["unit"], "ratio")
        self.assertIn("knees caving in (front view)", ctx["not_measurable"])


class Ask(unittest.TestCase):
    def setUp(self):
        for name, val in (("api_key", FAKE_KEY), ("model", "test/model")):
            p = mock.patch.object(settings, name, return_value=val)
            p.start(); self.addCleanup(p.stop)

    def call(self, resp=None, history=(), lang="en"):
        with mock.patch.object(coach.requests, "post", return_value=resp or FakeResp()) as post:
            out = coach.ask(OLD_REPORT, list(history), "What are my weak points?", lang=lang)
        return out, post.call_args.kwargs

    def test_request_holds_prompt_set_history_and_question(self):
        hist = [coach.message("user", "hi"), coach.message("assistant", "hello")]
        (reply, why, cut), kw = self.call(history=hist, lang="pl")
        msgs = kw["json"]["messages"]
        self.assertEqual((reply, why, cut), ("Coach reply.", None, False))
        self.assertIn("did NOT watch the video", msgs[0]["content"])
        self.assertIn("Polish", msgs[0]["content"])
        self.assertTrue(msgs[1]["content"].startswith("set = "))
        self.assertEqual([m["role"] for m in msgs[2:]], ["user", "assistant", "user"])
        self.assertEqual(msgs[-1]["content"], "What are my weak points?")
        self.assertNotIn("t", msgs[2])                    # timestamps stay on disk
        self.assertEqual(kw["json"]["max_tokens"], coach.MAX_TOKENS)

    def test_key_only_in_header_and_no_path_in_body(self):
        _, kw = self.call()
        body = json.dumps(kw["json"])
        self.assertNotIn(FAKE_KEY, body)
        self.assertNotIn("Users", body)
        self.assertEqual(kw["headers"]["Authorization"], "Bearer " + FAKE_KEY)

    def test_history_is_capped(self):
        hist = [coach.message("user" if i % 2 == 0 else "assistant", str(i)) for i in range(50)]
        _, kw = self.call(history=hist)
        self.assertEqual(len(kw["json"]["messages"]), 2 + coach.HISTORY_SENT + 1)

    def test_cut_short_and_failures(self):
        self.assertEqual(self.call(FakeResp(finish="length"))[0], ("Coach reply.", None, True))
        self.assertEqual(self.call(FakeResp(status=402))[0], (None, "no_credits", False))
        self.assertEqual(self.call(FakeResp(content="  "))[0], (None, "empty", False))

    def test_no_key_sends_nothing(self):
        with mock.patch.object(settings, "api_key", return_value=None), \
                mock.patch.object(coach.requests, "post") as post:
            self.assertEqual(coach.ask(OLD_REPORT, [], "hi"), (None, "no_key", False))
        post.assert_not_called()


class Endpoints(unittest.TestCase):
    JOB = "0" * 31 + "1"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / self.JOB).mkdir()
        (self.tmp / self.JOB / "report.json").write_text(json.dumps(OLD_REPORT), encoding="utf-8")
        p = mock.patch.object(server, "JOBS_DIR", self.tmp)
        p.start(); self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_answer_is_saved_and_read_back(self):
        with mock.patch.object(coach, "ask", return_value=("Do this.", None, True)) as ask:
            out = server.chat_ask(self.JOB, server.ChatIn(message="  plan?  ", lang="pl"))
        self.assertEqual(ask.call_args.args[2], "plan?")
        self.assertEqual(ask.call_args.kwargs["cfg"]["name"],      # found by name, labels in Polish
                         i18n.localize_exercise(rules.load_exercise("rdl"), "pl")["name"])
        self.assertEqual([m["role"] for m in out["messages"]], ["user", "assistant"])
        self.assertTrue(out["messages"][1]["cut_short"])
        with mock.patch.object(settings, "api_key", return_value=None):
            got = server.chat_history(self.JOB)
        self.assertEqual(len(got["messages"]), 2)
        self.assertFalse(got["available"])
        self.assertNotIn("key", json.dumps(got).lower().replace("api_key", ""))
        server.chat_clear(self.JOB)
        self.assertEqual(server.chat_history(self.JOB)["messages"], [])

    def test_failure_saves_nothing_and_returns_the_reason(self):
        with mock.patch.object(coach, "ask", return_value=(None, "rate_limited", False)):
            with self.assertRaises(HTTPException) as e:
                server.chat_ask(self.JOB, server.ChatIn(message="hi"))
        self.assertEqual((e.exception.status_code, e.exception.detail), (502, "rate_limited"))
        self.assertFalse((self.tmp / self.JOB / "chat.json").exists())

    def test_bad_input(self):
        for msg, code in (("   ", "empty"), ("x" * (coach.MAX_USER_CHARS + 1), "too_long")):
            with self.assertRaises(HTTPException) as e:
                server.chat_ask(self.JOB, server.ChatIn(message=msg))
            self.assertEqual(e.exception.detail, code)
        with self.assertRaises(HTTPException) as e:
            server.chat_history("../../etc")
        self.assertEqual(e.exception.status_code, 404)

    def test_one_question_at_a_time(self):
        server._chat_busy.add(self.JOB)
        self.addCleanup(server._chat_busy.discard, self.JOB)
        with self.assertRaises(HTTPException) as e:
            server.chat_ask(self.JOB, server.ChatIn(message="hi"))
        self.assertEqual((e.exception.status_code, e.exception.detail), (409, "busy"))


if __name__ == "__main__":
    unittest.main()
