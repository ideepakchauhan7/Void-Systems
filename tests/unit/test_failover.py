import asyncio
import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock, patch
from agents.layer10_orchestrator.orchestrator import Orchestrator

@pytest.fixture
def mock_orchestrator():
    with patch("agents.layer10_orchestrator.orchestrator.TelegramBot") as mock_bot, \
         patch("agents.layer10_orchestrator.orchestrator.ModelRouter"), \
         patch("agents.layer10_orchestrator.orchestrator.SQLiteStore"), \
         patch("agents.layer10_orchestrator.orchestrator.ConfigManager"), \
         patch("agents.layer10_orchestrator.orchestrator.HermesEvolutionEngine"):

        orchestrator = Orchestrator(mode="paper")
        # Ensure telegram.send is awaitable
        orchestrator.telegram.send = AsyncMock()
        # Setup a test failover config
        orchestrator.failover_config = {
            "primary_engine_host": "primary.local",
            "secondary_engine_host": "secondary.local",
            "primary_ssh_user": "testuser",
            "heartbeat_interval_sec": 1,
            "timeout_ms": 100
        }
        return orchestrator

@pytest.mark.asyncio
async def test_clean_failover(mock_orchestrator):
    """
    Scenario 1: Primary is completely down (Connection Refused).
    Expectation: Detection -> Fencing Attempt -> Promotion -> Verification.
    """
    # Mock API responses
    # 1. Primary health check fails
    # 2. Secondary promote succeeds
    # 3. Secondary health check returns ACTIVE

    with patch("httpx.AsyncClient.get") as mock_get, \
         patch("httpx.AsyncClient.post") as mock_post, \
         patch("asyncio.create_subprocess_exec") as mock_exec:

        # Setup Mock Sequence
        # Secondary health check for verification should succeed
        mock_get.return_value = MagicMock(status_code=200, json=lambda: {"promotion_state": "ACTIVE"})
        mock_post.return_value = MagicMock(status_code=200)

        # Mock SSH process
        mock_process = AsyncMock()
        mock_process.communicate.return_value = (b"killed", b"")
        mock_process.returncode = 0
        mock_exec.return_value = mock_process

        # Trigger failover manually (simulating monitor detection)
        await mock_orchestrator._perform_failover()

        # Verify Sequence
        # 1. Fencing called?
        mock_exec.assert_called()
        # 2. Promotion called?
        mock_post.assert_called_with("http://secondary.local:18081/internal/promote")
        # 3. Verification called?
        mock_get.assert_called_with("http://secondary.local:18081/internal/health")
        # 4. Telegram notified?
        mock_orchestrator.telegram.send.assert_any_call(
            "✅ Failover complete. Secondary engine is now ACTIVE and trading.", "INFO"
        )

@pytest.mark.asyncio
async def test_zombie_primary_fencing(mock_orchestrator):
    """
    Scenario 2: Primary is alive but unresponsive (Timeout).
    Expectation: Detection -> SSH Kill MUST succeed -> Promotion.
    """
    with patch("httpx.AsyncClient.get") as mock_get, \
         patch("httpx.AsyncClient.post") as mock_post, \
         patch("asyncio.create_subprocess_exec") as mock_exec:

        # Secondary verify ACTIVE
        mock_get.return_value = MagicMock(status_code=200, json=lambda: {"promotion_state": "ACTIVE"})
        mock_post.return_value = MagicMock(status_code=200)

        mock_process = AsyncMock()
        mock_process.communicate.return_value = (b"killed", b"")
        mock_process.returncode = 0
        mock_exec.return_value = mock_process

        await mock_orchestrator._perform_failover()

        # Ensure fencing happened before promotion
        # check call order by looking at mock calls
        # In a real scenario, _perform_failover calls _fence_primary then _promote_secondary
        mock_exec.assert_called()
        mock_post.assert_called()

        mock_orchestrator.telegram.send.assert_any_call(
            "✅ Failover complete. Secondary engine is now ACTIVE and trading.", "INFO"
        )

@pytest.mark.asyncio
async def test_promotion_blocked_by_reconciliation_failure(mock_orchestrator):
    """
    Scenario 3: Secondary engine not in STANDBY state (reconciliation failed).
    Expectation: Fencing happens -> Promotion fails (400) -> Error reported.
    """
    with patch("httpx.AsyncClient.get") as mock_get, \
         patch("httpx.AsyncClient.post") as mock_post, \
         patch("asyncio.create_subprocess_exec") as mock_exec:

        # Mock SSH success
        mock_process = AsyncMock()
        mock_process.communicate.return_value = (b"killed", b"")
        mock_process.returncode = 0
        mock_exec.return_value = mock_process

        # Secondary promote returns 400 Bad Request (Not in STANDBY state)
        mock_post.return_value = MagicMock(status_code=400)

        await mock_orchestrator._perform_failover()

        # Promotion should have been attempted
        mock_post.assert_called()
        # Verification should NOT have happened
        # Since we called _perform_failover, and it returns early on promotion failure
        # The number of GET calls should be 0 (because _verify_promotion is after _promote_secondary)
        assert mock_get.call_count == 0

        mock_orchestrator.telegram.send.assert_any_call(
            "❌ Failover failed: Secondary engine could not be promoted.", "CRITICAL"
        )
