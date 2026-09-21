#!/usr/bin/env bash
set -euo pipefail

# Configuration
CONFIG_PATH="config.yaml"
MODE="paper"
HEALTH_PORT=18081
REPLAY_FILE="runtime/drill_trigger.jsonl"
ENGINE_BIN="./build/trading_engine"
LOG_FILE="runtime/recovery_drill.log"

# Ensure runtime directory exists
mkdir -p runtime

# 1. Create the drill trigger replay file
echo "Creating drill trigger replay file: $REPLAY_FILE"
echo '{"type":"snapshot","symbol":"DRILL_TRIGGER","seq":1,"bids":[[100.0,1],[99.0,1],[98.0,1],[97.0,1],[96.0,1]],"asks":[[101.0,1],[102.0,1],[103.0,1],[104.0,1],[105.0,1]],"ltp":100.0}' > "$REPLAY_FILE"

# Helper to wait for engine readiness
wait_for_engine() {
    echo "Waiting for engine to become ready on port $HEALTH_PORT..."
    until curl -s "http://localhost:$HEALTH_PORT/healthz" | grep -q "ok"; do
        sleep 0.5
    done
    echo "Engine is ready."
}

# Helper to verify state
verify_state() {
    local stage=$1
    echo "Verifying state for $stage..."

    POSITIONS=$(curl -s "http://localhost:$HEALTH_PORT/internal/positions")
    ORDERS=$(curl -s "http://localhost:$HEALTH_PORT/internal/orders")

    echo "Positions: $POSITIONS"
    echo "Orders: $ORDERS"

    # We expect 1 position and 1 open order
    POS_COUNT=$(echo "$POSITIONS" | grep -o '"qty":[^,}]*' | wc -l)
    ORD_COUNT=$(echo "$ORDERS" | grep -o '"id":[^,}]*' | wc -l)

    if [ "$POS_COUNT" -eq 1 ] && [ "$ORD_COUNT" -eq 1 ]; then
        echo "State verification PASSED."
    else
        echo "State verification FAILED: Positions=$POS_COUNT, Orders=$ORD_COUNT"
        exit 1
    fi
}

# --- EXECUTION ---

echo "--- STARTING RECOVERY DRILL ---"
echo "$(date) - Starting drill" > "$LOG_FILE"

# Step 1: Start the engine
echo "Step 1: Starting engine..."
VOID_SYSTEMS_DURATION_SEC=3600 $ENGINE_BIN --mode "$MODE" --config "$CONFIG_PATH" --health-port "$HEALTH_PORT" --replay "$REPLAY_FILE" > "$LOG_FILE" 2>&1 &
ENGINE_PID=$!

wait_for_engine

# Step 2: Pre-crash verification
verify_state "PRE-CRASH"

# Step 3: The Crash (SIGKILL)
echo "Step 3: Crashing engine (PID $ENGINE_PID) with SIGKILL..."
kill -9 $ENGINE_PID

# Step 4: The Recovery (Restart)
echo "Step 4: Restarting engine to test recovery..."
VOID_SYSTEMS_DURATION_SEC=3600 $ENGINE_BIN --mode "$MODE" --config "$CONFIG_PATH" --health-port "$HEALTH_PORT" --replay "$REPLAY_FILE" >> "$LOG_FILE" 2>&1 &
ENGINE_PID=$!

wait_for_engine

# Step 5: Post-crash verification
verify_state "POST-CRASH"

# Step 6: Reconciliation check
echo "Step 6: Running pre-live check for reconciliation..."
if $ENGINE_BIN --pre-live-check --mode "$MODE" --config "$CONFIG_PATH"; then
    echo "Reconciliation PASSED."
else
    echo "Reconciliation FAILED."
    exit 1
fi

echo "--- RECOVERY DRILL SUCCESSFUL ---"
kill $ENGINE_PID
echo "Drill complete. Evidence logged to $LOG_FILE."
