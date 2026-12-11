"""Score the pipeline against eval/labels.csv and print a Markdown table for the README.

    python eval/run_eval.py              # every clip
    python eval/run_eval.py squat        # only clips of one lift

labels.csv has an optional "lift" column (rdl, squat, deadlift, sumo, bench); empty means rdl.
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
    only = sys.argv[1] if len(sys.argv) > 1 else None
    rows = [r for r in rows if not only or (r.get("lift") or "rdl") == only]
    table = ["| clip | lift | expected | got | faults found | correct? |", "|---|---|---|---|---|---|"]
    correct = judged = 0
    for r in rows:
        lift = r.get("lift") or "rdl"
        rep = analyze(str(ROOT / "eval" / r["video"]), lift, r["crop"] or None,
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
        table.append(f"| {r['name']} | {lift} | {r['expected']} | {got} | {faults} | {mark} |")
    table.append("")
    table.append(f"**{correct}/{judged} correct on clips it judged; "
                 f"{len(rows) - judged} abstained (couldn't see the body clearly).**")
    print("\n".join(table))
    if only:
        return   # a one-lift run doesn't overwrite the full table
    (ROOT / "eval" / "results.md").write_text("\n".join(table) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
