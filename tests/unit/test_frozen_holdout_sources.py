"""A frozen forward holdout pins its strategy sources by sha256 and its observer
fails closed on any mismatch, at the next evening refresh. MFT-165 (2026-09-27)
and MFT-170 (2026-09-30) each changed a pinned file without re-hashing, and only
a later read caught it. This fails at commit instead: a change to a pinned file
needs a recorded, approved amendment to the protocol in the same change."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPORTS = Path("intelligence/agents/reports")


def test_every_frozen_holdout_source_matches_its_protocol() -> None:
    protocols = [p for p in sorted(REPORTS.glob("*/protocol.json"))
                 if "frozen_source_sha256" in json.loads(p.read_text())]
    assert protocols, "no frozen protocol found; has the reports directory moved?"
    stale = []
    for path in protocols:
        for source, expected in json.loads(path.read_text())["frozen_source_sha256"].items():
            actual = hashlib.sha256(Path(source).read_bytes()).hexdigest()
            if actual != expected:
                stale.append(f"{path}: {source} is {actual[:12]}, pinned {expected[:12]}")
    assert not stale, ("frozen source changed without a protocol amendment "
                       "(approval + record, see the protocol's 'amendments'):\n" + "\n".join(stale))
