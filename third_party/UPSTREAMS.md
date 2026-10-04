# Pinned upstream sources

These source snapshots are unmodified and were exported from the commits below.
VOID-owned adapters and experimental patches live under `intelligence/agents/`.

| Project | Origin | Commit | License | Local path |
|---|---|---|---|---|
| TradingAgents | https://github.com/TauricResearch/TradingAgents | `8b22d43d01d9ddda5d686d093d5385884622f3de` | Apache-2.0 (`LICENSE`) | `third_party/TradingAgents/` |
| LLM-RL Finance Trader | https://github.com/franjgs/llm-rl-finance-trader | `735f467361ab08ecc8e31f1f7e4b42837e48fd25` | MIT (`LICENSE`) | `third_party/llm-rl-finance-trader/` |
| Automate Strategy Finding | https://github.com/kouzhizhuo/Automate-Strategy-Finding-with-LLM-in-Quant-investment | `ebcb5ed44a71664316c99b021026358a44aef38d` | No license file at reviewed revision | Reference only; no source copied into VOID |

The first two directories preserve upstream licenses and notices. Do not update
these snapshots in place; review a new commit and its dependency impact before
replacing either pin. The third repository remains outside this worktree until
its owner grants permission to copy or adapt its source.

## Integration status

- TradingAgents runs only through the VOID adapter, which overrides its market
  data callables with a validated local snapshot and uses the Ollama-compatible
  local provider by default. The pinned tree remains unchanged.
- The RL repository's `train_model.py` executes its workflow at import time and
  its environment uses same-close fills and sale proceeds as reward. VOID's
  budget environment is separate and causal. SB3 training stays unavailable
  until exact compatible Gymnasium/SB3/Torch pins can be installed and verified
  in the existing `.venv`.
- The pinned PPO environment is a research challenger. It emits sleeve budget
  multipliers only and has no order/execution interface.
