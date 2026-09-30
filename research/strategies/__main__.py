import json
import sys

from strategies import cell_manifests, load


def _cells_by_slug() -> dict[str, list[str]]:
    from agents.research.alpha_candidate_ranker import load_deduped_evidence_corpus
    from strategies import slug_for_pool

    evidence, _ = load_deduped_evidence_corpus()
    out: dict[str, list[str]] = {}
    for e in evidence:
        out.setdefault(slug_for_pool(e.strategy) or "(unregistered)", []).append(e.name)
    return out


def main(argv: list[str]) -> int:
    pools = load()
    if argv[:1] == ["list"]:
        cells, manifests = _cells_by_slug(), cell_manifests()
        for slug, m in pools.items():
            print(f"{slug:28} {len(cells.get(slug, []))} cell(s)  {m['name']}")
            for name in sorted(cells.get(slug, [])):
                print(f"    {name}{'  [manifest]' if name in manifests else ''}")
        return 0
    if len(argv) == 2 and argv[0] == "rank":
        from agents.research.alpha_candidate_ranker import rank_candidates

        target = argv[1]
        slug = target if target in pools else next(
            (s for s, names in _cells_by_slug().items() if target in names), None)
        if slug is None or slug == "(unregistered)":
            print(f"unknown pool or cell: {target}")
            return 2
        cell = None if target == slug else target
        rows = rank_candidates(strategy=slug, cell=cell)
        print(json.dumps({"pool": slug, "cell": cell, "candidates": len(rows),
                          "promotable": sum(r["recommendation"] == "PAPER_TRADE" for r in rows)}))
        return 0
    print(__import__("strategies").__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
