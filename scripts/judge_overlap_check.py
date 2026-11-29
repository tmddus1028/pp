"""Cross-check of the outcome-eval judge with no LLM: does the judge's same/partial/none follow
plain text overlap between each AI strategy and the wording the applicant really added?

uv run python scripts/judge_overlap_check.py                 # label sonnet-v2
uv run python scripts/judge_overlap_check.py --label pilot-sonnet

Overlap = share of the added wording's character 3-grams (claim after minus claim before) that
also appear in the strategy's title + description. Reads data/eval/outcome/cases.jsonl and the
graded runs in data/outputs/outcome_runs/<label>/ (outside git; rerun outcome_eval.py to get them).
High overlap does not prove the same meaning; it only shows the judge is not handing out "same"
at random.
"""

import argparse
import difflib
import json
import random
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data/eval/outcome/cases.jsonl"
RUNS = ROOT / "data/outputs/outcome_runs"


def clean(text):
    return re.sub(r"</?u>", "", text or "")


def added_words(before, after):
    a, b = clean(before).split(), clean(after).split()
    out = []
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            out += b[j1:j2]
    return " ".join(out)


def grams(text, n=3):
    text = re.sub(r"[\s\W_]+", "", text)
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def auc(pos, neg):
    """Probability that a positive scores above a negative (ties count half)."""
    return sum((p > q) + 0.5 * (p == q) for p in pos for q in neg) / (len(pos) * len(neg))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="sonnet-v2")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    rows = []
    for line in CASES.open(encoding="utf-8"):
        case = json.loads(line)
        path = RUNS / args.label / f"{case['application']}.json"
        if not case.get("ok") or case.get("outcome") != "resolved" or not path.exists():
            continue
        run = json.loads(path.read_text(encoding="utf-8"))
        if not run.get("ok") or not run.get("verdicts"):
            continue
        added = grams(added_words(case["claim_before"], case["claim_after"])) - grams(clean(case["claim_before"]))
        if len(added) < 10:  # nothing meaningful was added
            continue
        for verdict in run["verdicts"]:
            strategy = run["strategies"][verdict["index"]]
            text = grams(strategy["title"] + " " + strategy["description"])
            rows.append((verdict["match"], len(added & text) / len(added), case["application"]))

    if not rows:
        sys.exit(f"no graded runs under {RUNS / args.label}")
    by = {}
    for match, overlap, _ in rows:
        by.setdefault(match, []).append(overlap)
    print(f"{args.label}: strategies {len(rows)}, cases {len({r[2] for r in rows})}")
    for match in ("same", "partial", "none"):
        values = by.get(match, [])
        if values:
            print(f"  {match:8s} n={len(values):3d}  overlap median {statistics.median(values):.2f}  mean {statistics.mean(values):.2f}")
    hit = [o for m, o, _ in rows if m in ("same", "partial")]
    miss = by.get("none", [])
    print(f"  AUC same vs none {auc(by.get('same', [0]), miss):.2f}, partial+ vs none {auc(hit, miss):.2f}")
    labels = [m for m, _, _ in rows]
    random.Random(0).shuffle(labels)
    hit = [o for (_, o, _), m in zip(rows, labels) if m in ("same", "partial")]
    miss = [o for (_, o, _), m in zip(rows, labels) if m == "none"]
    print(f"  shuffled labels (chance): {auc(hit, miss):.2f}")


if __name__ == "__main__":
    main()
