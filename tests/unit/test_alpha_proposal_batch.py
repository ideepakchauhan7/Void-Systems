import hashlib
import json

import pytest

from research.data.research.alpha_proposal_batch import freeze_proposal_batch, validate_expression


def _proposal(expression="rank(close / rolling_mean(close, 20))"):
    return {
        "proposal_id": "alpha-001",
        "expression": expression,
        "rationale": "Short-term relative strength may persist.",
        "data_dependencies": ["close"],
        "horizon": "daily",
        "expected_decay": "weeks",
        "cost_class": "cash_equity_daily",
        "falsifying_test": "Fails if net return is non-positive out of sample.",
    }


def test_expression_parser_allows_only_safe_arithmetic_and_registered_columns():
    assert validate_expression("rank(close / rolling_mean(close, 20))",
                               allowed_columns={"close"}) == "rank(close / rolling_mean(close, 20))"
    for expression in ("__import__('os').system('id')", "close.__class__", "close[0]", "unknown + 1"):
        with pytest.raises(ValueError):
            validate_expression(expression, allowed_columns={"close"})


def test_batch_freezes_hashes_and_is_write_once(tmp_path):
    digest = hashlib.sha256(b"fixture").hexdigest()
    path = tmp_path / "batch.json"
    batch = freeze_proposal_batch(
        family="momentum", batch_id="batch-01", approved_families={"momentum"},
        allowed_columns={"close"}, proposals=[_proposal()], source_hash=digest,
        model_hash=digest, prompt_hash=digest, output_path=path,
    )
    loaded = json.loads(path.read_text())
    assert loaded["batch_hash"] == batch["batch_hash"]
    assert loaded["proposal_count"] == 1
    with pytest.raises(FileExistsError):
        freeze_proposal_batch(
            family="momentum", batch_id="batch-01", approved_families={"momentum"},
            allowed_columns={"close"}, proposals=[_proposal()], source_hash=digest,
            model_hash=digest, prompt_hash=digest, output_path=path,
        )


def test_batch_rejects_unapproved_families_unsafe_expressions_and_more_than_ten(tmp_path):
    digest = hashlib.sha256(b"fixture").hexdigest()
    kwargs = dict(batch_id="batch-02", approved_families={"momentum"},
                  allowed_columns={"close"}, source_hash=digest, model_hash=digest,
                  prompt_hash=digest, output_path=tmp_path / "batch.json")
    with pytest.raises(ValueError, match="family is not approved"):
        freeze_proposal_batch(family="unapproved", proposals=[], **kwargs)
    with pytest.raises(ValueError, match="unsupported expression"):
        freeze_proposal_batch(family="momentum", proposals=[_proposal("close.real")], **kwargs)
    with pytest.raises(ValueError, match="at most ten"):
        freeze_proposal_batch(family="momentum", proposals=[_proposal(f"close + {i}") for i in range(11)], **kwargs)
