"""Reject false benchmark claims even when measurement commands exit zero."""
import copy
import pytest
from benchmarks.verify_results import validate_micro


def cross_core_records():
    return [dict(stage="spsc_cross_core_handoff", run=i, completed_events=10,
                 samples=10, elapsed_ns=100000000, completed_events_per_sec=100,
                 p50_ns=10, p95_ns=20, p99_ns=30, sent=10, received=10,
                 sequence_mismatches=0, affinity_verified=True,
                 producer_cpu=0, consumer_cpu=2, producer_package=0, consumer_package=0,
                 producer_physical_core=0, consumer_physical_core=1) for i in range(1, 6)]


def test_consistent_completed_event_evidence_is_accepted():
    assert validate_micro(cross_core_records(), {"spsc_cross_core_handoff": 10}) == 5


@pytest.mark.parametrize("corruption, reason", [
    ({"completed_events_per_sec": 200}, "throughput inconsistent"),
    ({"received": 9}, "queue integrity failure"),
    ({"consumer_physical_core": 0}, "SMT siblings"),
    ({"run": 2}, "duplicate or invalid run"),
    ({"p50_ns": 40}, "invalid percentiles"),
])
def test_corrupted_evidence_is_rejected(corruption, reason):
    rows = copy.deepcopy(cross_core_records())
    rows[0].update(corruption)
    with pytest.raises(ValueError, match=reason):
        validate_micro(rows, {"spsc_cross_core_handoff": 10})
