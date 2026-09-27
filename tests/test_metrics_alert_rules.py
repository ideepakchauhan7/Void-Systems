"""Small regression check for the paper latency error-budget alert."""

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "infrastructure/ops/monitoring/alerts/check_metrics_alerts.sh"
RULES = ROOT / "infrastructure/ops/monitoring/alerts/rules.json"


def test_latency_budget():
    script = CHECKER.read_text().split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    with tempfile.TemporaryDirectory() as directory:
        for good, expect_alert in ((99, False), (98, True)):
            metrics = "\n".join(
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
        first_poll = subprocess.run(
            [sys.executable, "-c", script, str(RULES), f"{directory}/fresh.json", "void_systems_dropped_messages_total 1"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "dropped messages increased by 1" in first_poll.stdout


if __name__ == "__main__":
    test_latency_budget()
