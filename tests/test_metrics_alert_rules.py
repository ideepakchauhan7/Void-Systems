"""Small regression check for the paper latency error-budget alert."""

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "infrastructure/ops/monitoring/alerts/check_metrics_alerts.sh"
RULES = ROOT / "infrastructure/ops/monitoring/alerts/rules.json"
BASE_METRICS = "\n".join(f"{name} 0" for name in (
    "void_systems_max_drawdown_paise", "void_systems_risk_locked",
    "void_systems_reconnects_total", "void_systems_book_gaps_total",
    "void_systems_stale_feed_events_total", "void_systems_dropped_messages_total",
))
OTHER_LATENCY = "\n".join(
    f'void_systems_latency_us_bucket{{stage="{stage}",le="+Inf"}} 0'
    for stage in ("gateway", "end_to_end", "risk")
)
EMPTY_FEED_LATENCY = 'void_systems_latency_us_bucket{stage="feed_to_signal",le="+Inf"} 0'


def test_latency_budget():
    script = CHECKER.read_text().split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    with tempfile.TemporaryDirectory() as directory:
        for good, expect_alert in ((99, False), (98, True)):
            metrics = BASE_METRICS + "\n" + OTHER_LATENCY + "\n" + "\n".join(
                f'void_systems_latency_us_bucket{{stage="feed_to_signal",le="{limit}"}} {count}'
                for limit, count in (("250", good), ("1000", 100), ("+Inf", 100))
            )
            result = subprocess.run(
                [sys.executable, "-c", script, str(RULES), f"{directory}/state.json", metrics],
                capture_output=True,
                text=True,
                check=True,
            )
            assert ("feed_to_signal p99 latency" in result.stdout) == expect_alert
        dropped_metrics = "\n".join((
            BASE_METRICS.replace("void_systems_dropped_messages_total 0", "void_systems_dropped_messages_total 1"),
            OTHER_LATENCY, EMPTY_FEED_LATENCY,
        ))
        first_poll = subprocess.run(
            [sys.executable, "-c", script, str(RULES), f"{directory}/fresh.json", dropped_metrics],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "dropped messages increased by 1" in first_poll.stdout


def test_missing_safety_metrics_fail_closed(tmp_path):
    script = CHECKER.read_text().split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    state = tmp_path / "state.json"
    state.write_text("previous state", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", script, str(RULES), str(state), "unrelated_metric 1"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 10
    assert "required metrics missing or invalid" in result.stdout
    assert state.read_text(encoding="utf-8") == "previous state"

    missing_latency = subprocess.run(
        [sys.executable, "-c", script, str(RULES), str(state), BASE_METRICS],
        capture_output=True, text=True, check=False,
    )
    assert missing_latency.returncode == 10
    assert "latency metrics missing or invalid" in missing_latency.stdout
    assert state.read_text(encoding="utf-8") == "previous state"


if __name__ == "__main__":
    test_latency_budget()
