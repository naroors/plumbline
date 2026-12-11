"""web/md.js, the formatter for coach replies: run through Node (skipped when Node isn't installed)."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


def render(*texts: str) -> list[str]:
    script = ("const {render} = require(process.argv[1]); let d='';"
              "process.stdin.on('data', c => d += c).on('end', () => "
              "process.stdout.write(JSON.stringify(JSON.parse(d).map(render))));")
    out = subprocess.run([NODE, "-e", script, str(ROOT / "web" / "md.js")], input=json.dumps(texts),
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "Node.js not installed")
class Markdown(unittest.TestCase):
    def test_nothing_from_the_model_becomes_markup(self):
        for evil in ('<img src=x onerror=alert(1)>', '**<script>alert(1)</script>**', '| <b>a</b> | b |\n|---|---|\n| <i>c</i> | d |',
                     '- <a href="javascript:alert(1)">x</a>', '`<svg onload=alert(1)>`', '## <iframe>'):
            with self.subTest(evil=evil):
                html = render(evil)[0]
                self.assertNotRegex(html, r"<(img|script|b|i|a|svg|iframe)[\s>]")
                self.assertIn("&lt;", html)

    def test_headings_bold_italic_code(self):
        html = render("## Your weak points\nThe **main** one is *shin* angle, see `rep 2`.")[0]
        self.assertEqual(html, '<p class="md-h">Your weak points</p>'
                               '<p>The <strong>main</strong> one is <em>shin</em> angle, see <code>rep 2</code>.</p>')

    def test_lists_nest_and_number(self):
        html = render("Plan:\n1. Week one\n   - goblet squats\n   - ankle mobility\n2. Week two\n\n- done")[0]
        self.assertEqual(html, "<p>Plan:</p><ol><li>Week one<ul><li>goblet squats</li><li>ankle mobility</li></ul></li>"
                               "<li>Week two</li></ol><ul><li>done</li></ul>")
        self.assertIn('<ol start="3">', render("3. third\n4. fourth")[0])

    def test_table_and_rule(self):
        html = render("| Day | Work |\n|:---|---:|\n| Mon | **RDL** 3x8 |\n---\nend")[0]
        self.assertIn("<thead><tr><th>Day</th><th>Work</th></tr></thead>", html)
        self.assertIn("<td><strong>RDL</strong> 3x8</td>", html)
        self.assertIn("<hr><p>end</p>", html)

    def test_plain_text_and_line_breaks(self):
        self.assertEqual(render("one\ntwo\n\nthree")[0], "<p>one<br>two</p><p>three</p>")
        self.assertEqual(render("5 * 3 * 2 and a_b_c")[0], "<p>5 * 3 * 2 and a_b_c</p>")
        self.assertEqual(render("")[0], "")


if __name__ == "__main__":
    unittest.main()
