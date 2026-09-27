from unittest.mock import patch

import pytest

from infrastructure.ops.scripts.clock_sync_evidence import capture_clock_sync


def test_clock_evidence_requires_a_measured_synchronized_offset() -> None:
    with patch("infrastructure.ops.scripts.clock_sync_evidence._run", side_effect=[
        "yes\n", "Leap: normal\nOffset: +3.084ms\n",
    ]):
        measured = capture_clock_sync()
    assert measured["status"] == "measured"
    assert measured["offset_ms"] == 3.084
    assert measured["source"] == "timedatectl timesync-status"

    with patch("infrastructure.ops.scripts.clock_sync_evidence._run", side_effect=[
        "no\n", None,
    ]):
        unknown = capture_clock_sync()
    assert unknown["status"] == "unknown"
    assert unknown["offset_ms"] is None
    assert unknown["error"]

    with patch("infrastructure.ops.scripts.clock_sync_evidence._run", side_effect=[
        None, "Last offset : -0.000123456 seconds\nLeap status : Normal\n",
    ]):
        chrony = capture_clock_sync()
    assert chrony["status"] == "measured"
    assert chrony["offset_ms"] == pytest.approx(-0.123456)
