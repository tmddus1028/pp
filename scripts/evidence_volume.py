"""How much a reviewer must read without PinPoint vs. how many evidence locations PinPoint links.

Needs the API running (.\\scripts\\start.ps1) and cases that already have saved AI strategies.

uv run python scripts/evidence_volume.py 15 68 69 70
uv run python scripts/evidence_volume.py --api http://127.0.0.1:8000 15

Pages = every uploaded or fetched document (publication, office action, cited references).
Evidence = distinct sources the saved strategies and element comparisons cite
(claim, office-action passage, specification paragraph, cited-reference passage).
"""

import argparse
import json
import re
import sys
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("case_ids", nargs="+", type=int)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    def get(path):
        return json.load(urllib.request.urlopen(args.api + path))

    apps = {c["id"]: c.get("application_number") or "" for c in get("/cases")}
    print("case | application | pages (by kind) | spec paragraphs | evidence linked (by kind)")
    for cid in args.case_ids:
        result = get(f"/cases/{cid}")["result"]
        advice = get(f"/cases/{cid}/advice")
        if not advice:
            print(f"{cid} | no saved strategies; open the case and create them first")
            continue
        pages = {}
        for doc in result["documents"]:
            pages[doc["kind"]] = pages.get(doc["kind"], 0) + len(doc.get("pages") or [])
        patent = next((d["text"] for d in result["documents"] if d["kind"] == "patent"), "")
        paragraphs = len(set(re.findall(r"\[(\d{4})\]", patent)))
        response = advice[-1]["response"]
        suggestion = response["suggestion"]
        used = set()
        for strategy in suggestion["strategies"]:
            used |= {g["evidence_id"] for g in strategy.get("grounding", [])}
        for element in suggestion.get("element_comparison") or []:
            used |= set(element.get("evidence_ids") or [])
        kinds = {s["evidence_id"]: s["kind"] for s in response["sources"]}
        by_kind = {}
        for evidence_id in used:
            kind = kinds.get(evidence_id, "unknown")
            by_kind[kind] = by_kind.get(kind, 0) + 1
        print(f"{cid} | {apps.get(cid, '')} | {sum(pages.values())} {pages} | {paragraphs} | {len(used)} {by_kind}")


if __name__ == "__main__":
    main()
