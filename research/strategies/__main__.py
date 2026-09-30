import json
import sys

from strategies import load


def main(argv: list[str]) -> int:
    if argv[:1] == ["list"]:
        for slug, m in load().items():
            print(f"{slug:28} {len(m['pools'])} pool(s)  {m['name']}")
        return 0
    if len(argv) == 2 and argv[0] == "rank" and argv[1] in load():
        from agents.research.alpha_candidate_ranker import rank_candidates

        rows = rank_candidates(strategy=argv[1])
        print(json.dumps({"strategy": argv[1], "candidates": len(rows),
                          "promotable": sum(r["recommendation"] == "PAPER_TRADE" for r in rows)}))
        return 0
    print(__doc__ or "usage: python -m strategies list | rank <slug>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
