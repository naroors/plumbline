"""Score the pipeline against eval/labels.csv and print a Markdown table for the README.

    python eval/run_eval.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cli import analyze  # noqa: E402


def verdict(report: dict) -> str:
    s = report["summary"]
    if s["judged"] == 0:
        return "can't judge"
    return "bad" if s["faults"] else "good"


def main():
    rows = list(csv.DictReader(open(ROOT / "eval" / "labels.csv", encoding="utf-8")))
    table = ["| clip | expected | got | faults found | correct? |", "|---|---|---|---|---|"]
    correct = judged = 0
    for r in rows:
        rep = analyze(str(ROOT / "eval" / r["video"]), "rdl", r["crop"] or None,
                      str(ROOT / "out" / r["name"]), use_llm=False)
        got = verdict(rep)
        faults = ", ".join(f["check"] for f in rep["summary"]["faults"]) or "none"
        if got == "can't judge":
            mark = "abstained"
        else:
            judged += 1
            ok = got == r["expected"]
            exp = set(filter(None, r["expected_faults"].split(";")))
            if ok and exp:
                ok = exp <= {f["check"] for f in rep["summary"]["faults"]}
            correct += ok
            mark = "yes" if ok else "NO"
        table.append(f"| {r['name']} | {r['expected']} | {got} | {faults} | {mark} |")
    table.append("")
    table.append(f"**{correct}/{judged} correct on clips it judged; "
                 f"{len(rows) - judged} abstained (couldn't see the body clearly).**")
    print("\n".join(table))
    (ROOT / "eval" / "results.md").write_text("\n".join(table) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
