"""Language tests: AI request content, fallback reasons, template text, country lookup.

OpenRouter and the country services are faked, so these run offline and without a key.
    ..\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plumbline import feedback, i18n, rules, settings  # noqa: E402

FAKE_KEY = "sk-or-test-NOTREAL-1234"


def summary_for(lang: str, failing=(1, 2, 3)) -> dict:
    loc = i18n.localize_exercise(rules.load_exercise("rdl"), lang)
    res = [dict(id=i, checks={"knee_soft_not_squat": dict(passed=i not in failing),
                              "lockout": dict(passed=True)}) for i in range(1, 6)]
    return feedback.summarize(loc, res, "rep")


class FakeResp:
    def __init__(self, status=200, content="Tekst trenera.\nNastępna seria: biodra do tyłu."):
        self.status_code = status
        self._content = content
        self.text = json.dumps({"error": "x"})

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class AIRequest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(settings, "api_key", return_value=FAKE_KEY)
        p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(settings, "model", return_value="test/model")
        p.start(); self.addCleanup(p.stop)

    def sent(self, lang):
        with mock.patch.object(feedback.requests, "post", return_value=FakeResp()) as post:
            text, source, note = feedback.feedback(summary_for(lang), lang=lang)
        body = post.call_args.kwargs["json"]
        return text, source, note, body, post.call_args.kwargs["headers"]

    def test_polish_request_asks_for_polish_with_polish_findings(self):
        text, source, note, body, _ = self.sent("pl")
        system, user = body["messages"][0]["content"], json.loads(body["messages"][1]["content"])
        self.assertIn("Polish", system)
        self.assertIn("Następna seria:", system)
        self.assertIn("Kolana zginają się za mocno", user["faults"][0]["fault"])
        self.assertIn("Wypychaj biodra", user["faults"][0]["cue"])
        self.assertEqual(body["model"], "test/model")
        self.assertEqual((source, note), ("llm", None))
        self.assertTrue(text.startswith("Tekst trenera"))

    def test_english_request_has_no_language_rule(self):
        _, _, _, body, _ = self.sent("en")
        self.assertNotIn("Polish", body["messages"][0]["content"])
        self.assertIn("Knees bend too much", body["messages"][1]["content"])

    def test_key_goes_only_in_the_auth_header(self):
        _, _, _, body, headers = self.sent("pl")
        self.assertEqual(headers["Authorization"], f"Bearer {FAKE_KEY}")
        self.assertNotIn(FAKE_KEY, json.dumps(body))

    def test_failures_fall_back_to_polish_template_with_a_reason_code(self):
        cases = {401: "rejected", 402: "no_credits", 404: "model_not_found", 429: "rate_limited", 500: "error_500"}
        for status, code in cases.items():
            with self.subTest(status=status), mock.patch.object(feedback.requests, "post", return_value=FakeResp(status)):
                text, source, note = feedback.feedback(summary_for("pl"), lang="pl")
                self.assertEqual((source, note), ("template", code))
                self.assertTrue(text.startswith("Główny problem"))
                self.assertNotIn(FAKE_KEY, text)

    def test_empty_answer_and_network_error(self):
        with mock.patch.object(feedback.requests, "post", return_value=FakeResp(content="")):
            self.assertEqual(feedback.feedback(summary_for("pl"), lang="pl")[2], "empty")
        with mock.patch.object(feedback.requests, "post", side_effect=OSError("down")):
            self.assertEqual(feedback.feedback(summary_for("pl"), lang="pl")[2], "unreachable")

    def test_no_key_makes_no_request(self):
        with mock.patch.object(settings, "api_key", return_value=None), \
                mock.patch.object(feedback.requests, "post") as post:
            self.assertEqual(feedback.feedback(summary_for("pl"), lang="pl")[1:], ("template", "no_key"))
            post.assert_not_called()


class Template(unittest.TestCase):
    def test_no_double_full_stop_before_brackets(self):
        for lang in i18n.LANGS:
            with self.subTest(lang=lang):
                text = feedback.template_text(summary_for(lang), lang)
                self.assertNotIn(". (", text)

    def test_rep_list_uses_list_form(self):
        self.assertIn("powtórzenia 1, 2, 3", feedback.template_text(summary_for("pl"), "pl"))
        self.assertIn("reps 1, 2, 3", feedback.template_text(summary_for("en"), "en"))
        self.assertIn("powtórzenie 2 ", feedback.template_text(summary_for("pl", failing=(2,)), "pl"))

    def test_polish_plurals(self):
        self.assertEqual([i18n.unit("pl", "rep", n) for n in (1, 2, 5, 12, 22, 25)],
                         ["powtórzenie", "powtórzenia", "powtórzeń", "powtórzeń", "powtórzenia", "powtórzeń"])

    def test_every_exercise_has_polish_text(self):
        for f in rules.EXERCISES_DIR.glob("*.yaml"):
            cfg = rules.load_exercise(f.stem)
            self.assertTrue(cfg.get("i18n", {}).get("pl", {}).get("name"), f.stem)
            for cid, c in cfg["checks"].items():
                with self.subTest(exercise=f.stem, check=cid):
                    self.assertTrue(all(c.get("i18n", {}).get("pl", {}).get(k) for k in ("label", "short", "fault", "cue")))

    def test_message_keys_match(self):
        self.assertEqual(set(i18n.MESSAGES["en"]), set(i18n.MESSAGES["pl"]))


class OldSetNotes(unittest.TestCase):
    def report(self, lang, source="template"):
        summ = summary_for(lang)
        return dict(lang=lang, exercise=summ["exercise"], summary=summ, feedback_source=source,
                    feedback=feedback.template_text(summ, lang))

    def test_template_notes_are_rebuilt_in_the_asked_language(self):
        import server
        for old, new, start in (("en", "pl", "Główny problem"), ("pl", "en", "Main issue")):
            with self.subTest(old=old):
                out = server._notes_in(self.report(old), new)
                self.assertEqual(out["lang"], new)
                self.assertTrue(out["feedback"].startswith(start))
                self.assertEqual(out["feedback"], feedback.template_text(summary_for(new), new))

    def test_ai_notes_are_left_alone(self):
        import server
        rep = self.report("en", source="llm")
        self.assertIs(server._notes_in(rep, "pl"), rep)


class CountryLookup(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        server._locale_cache.clear()
        self.addCleanup(server._locale_cache.clear)

    def test_returns_only_country_and_suggestion(self):
        r = mock.Mock(ok=True); r.json.return_value = {"ip": "203.0.113.7", "country": "PL"}
        with mock.patch("requests.get", return_value=r):
            out = self.server.locale()
        self.assertEqual(out, {"country": "PL", "suggested": "pl"})
        self.assertNotIn("203.0.113.7", json.dumps(out) + json.dumps(self.server._locale_cache))

    def test_other_country_suggests_nothing(self):
        r = mock.Mock(ok=True); r.json.return_value = {"ip": "x", "country": "DE"}
        with mock.patch("requests.get", return_value=r):
            self.assertEqual(self.server.locale(), {"country": "DE", "suggested": None})

    def test_offline_gives_nothing_and_is_not_retried(self):
        with mock.patch("requests.get", side_effect=OSError("offline")) as get:
            self.assertEqual(self.server.locale(), {"country": None, "suggested": None})
            self.server.locale()
        self.assertEqual(get.call_count, 2)   # two services tried once, then cached

    def test_fallback_service_and_junk_answers(self):
        bad = mock.Mock(ok=True); bad.json.return_value = {"country": "<script>"}
        good = mock.Mock(ok=True, text="PL\n")
        with mock.patch("requests.get", side_effect=[bad, good]):
            self.assertEqual(self.server.locale()["country"], "PL")

    def test_can_be_switched_off(self):
        with mock.patch.dict("os.environ", {"PLUMBLINE_COUNTRY_LOOKUP": "off"}), \
                mock.patch("requests.get") as get:
            self.assertEqual(self.server.locale(), {"country": None, "suggested": None})
            get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
