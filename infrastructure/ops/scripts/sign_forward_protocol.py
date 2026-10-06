"""MFT-233: turn a reviewed MFT-181 draft into a signed promotion_protocol.json.

Run by the Head of Trading, never by a session on his behalf. The approval record
must already exist (MFT-181: approval before forward_start). The rule hash covers
every field but `approval`, so editing the protocol afterwards voids it.

  PYTHONPATH=research:intelligence .venv/bin/python infrastructure/ops/scripts/sign_forward_protocol.py \\
      --draft DRAFT.json --record docs/mft_readiness/evidence/RECORD.md \\
      --forward-start 2026-11-02T09:15:00+05:30 --cell ALPHA
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from data.research import forward_ledger as ledger


def sign(draft: Path, record: Path, forward_start: str, *, out: Path | None = None, now=None) -> Path:
    protocol = json.loads(draft.read_text())
    if protocol.get("status") != "DRAFT_NOT_APPROVED" or protocol.get("schema") != "MFT-181/v1":
        raise ValueError("Not an unsigned MFT-181 draft")
    now = ledger.timestamp(now or datetime.now(timezone.utc))
    if ledger.timestamp(forward_start) <= now:
        raise ValueError("forward_start must lie in the future: no retrospective qualification")
    out = Path(out or protocol["forward_ledger"])
    if (out / "promotion_protocol.json").exists():
        raise ValueError(f"{out} already holds a protocol; a new rule needs a new ledger")
    protocol.update(status="APPROVED_SHADOW_FORWARD", forward_start=ledger.timestamp(forward_start).isoformat())
    protocol["approval"] = {"name": "Deepak Chauhan", "role": "Head of Trading", "approved_at": now.isoformat(),
                            "record": str(record), "record_sha256": ledger.digest(record)}
    protocol["approval"]["rule_sha256"] = ledger.rule_hash(protocol)
    out.mkdir(parents=True, exist_ok=True)
    (out / "promotion_protocol.json").write_text(json.dumps(protocol, indent=2, sort_keys=True))
    ledger.load_protocol(out)  # the engine's own check; a failure leaves nothing approved
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--forward-start", required=True, help="timezone-aware, after now")
    parser.add_argument("--cell", required=True, help="alpha_name; its manifest's forward_ledger is repointed")
    args = parser.parse_args()
    out = sign(args.draft, args.record, args.forward_start)
    from strategies import ROOT
    manifests = sorted(ROOT.glob(f"*/cells/{args.cell}.json"))
    if len(manifests) != 1:
        raise SystemExit(f"Expected one manifest for {args.cell}, found {len(manifests)}")
    manifest = json.loads(manifests[0].read_text())
    manifest["forward_ledger"] = str(out) + "/"
    manifests[0].write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Signed {out / 'promotion_protocol.json'}; {manifests[0]} now points at it. "
          f"Install: systemctl --user enable --now void-forward-assessment@{args.cell}.timer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
