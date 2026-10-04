"""Optional SB3 training loop for the VOID strategy-budget challenger.

This module is import-safe. Training requires compatible, exact Gymnasium,
Stable-Baselines3 and PyTorch pins in VOID's existing `.venv`; model selection
and holdout evaluation are intentionally separate operations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np

from intelligence.agents.research.ppo_budget_env import BudgetEnvConfig, PPOBudgetEnv


@dataclass(frozen=True)
class TrainingSpec:
    seeds: tuple[int, ...] = (17, 29, 43, 71, 101)
    learning_rates: tuple[float, ...] = (3e-4, 1e-4)
    total_timesteps: int = 20_000
    hidden_units: tuple[int, int] = (64, 64)
    n_steps: int = 256
    batch_size: int = 64


def purged_chronological_split(row_count: int, *, train_fraction: float = 0.5,
                              validation_fraction: float = 0.2, outer_fraction: float = 0.15,
                              purge_rows: int = 1):
    """Return train/validation/outer/holdout indices separated by purge gaps.

    Rows represent decision intervals, so callers should set ``purge_rows`` at
    least as large as the maximum forward-return/label overlap in their data.
    The final holdout is never included in model selection.
    """
    if (row_count < 4 or not 0 < train_fraction < 1 or not 0 < validation_fraction < 1
            or not 0 < outer_fraction < 1):
        raise ValueError("row_count and split fractions must be positive")
    if train_fraction + validation_fraction + outer_fraction >= 1 or purge_rows < 0:
        raise ValueError("fractions must leave a holdout and purge_rows must be non-negative")
    train_end = int(row_count * train_fraction)
    validation_base_end = int(row_count * (train_fraction + validation_fraction))
    outer_base_end = int(row_count * (train_fraction + validation_fraction + outer_fraction))
    validation_start = train_end + purge_rows
    outer_start = validation_base_end + purge_rows
    holdout_start = outer_base_end + purge_rows
    if (train_end < 1 or validation_start >= validation_base_end
            or outer_start >= outer_base_end or holdout_start >= row_count):
        raise ValueError("not enough rows for requested chronological partitions and purge gaps")
    return {
        "train": np.arange(0, train_end, dtype=np.int64),
        "validation": np.arange(validation_start, validation_base_end, dtype=np.int64),
        "outer": np.arange(outer_start, outer_base_end, dtype=np.int64),
        "holdout": np.arange(holdout_start, row_count, dtype=np.int64),
    }


def _verified_model_path(manifest_path: Path, manifest: dict) -> Path:
    model_name = manifest.get("model")
    if not isinstance(model_name, str) or Path(model_name).name != model_name:
        raise ValueError("candidate manifest has an unsafe model path")
    model_path = manifest_path.parent / model_name
    model_file = model_path if model_path.suffix == ".zip" else model_path.with_suffix(".zip")
    expected_hash = manifest.get("model_sha256")
    if not model_file.is_file() or not isinstance(expected_hash, str):
        raise ValueError("candidate policy artifact is missing or has no integrity hash")
    actual_hash = hashlib.sha256(model_file.read_bytes()).hexdigest()
    if actual_hash != expected_hash:
        raise ValueError("candidate policy artifact hash mismatch; artifact may be stale or corrupt")
    return model_path


def train_candidates(
    train_features,
    train_portfolio_state,
    train_strategy_returns,
    *,
    output_dir: str | Path,
    run_id: str,
    feature_snapshot_hashes: list[str],
    portfolio_feasibility,
    risk_policy_hash: str,
    env_config: BudgetEnvConfig = BudgetEnvConfig(),
    spec: TrainingSpec = TrainingSpec(),
) -> list[Path]:
    """Train the preregistered CPU candidate grid on a train partition only."""
    if not run_id or Path(run_id).name != run_id or run_id in {".", ".."}:
        raise ValueError("run_id must be a single safe directory name")
    if not feature_snapshot_hashes or any(
        not isinstance(x, str) or len(x) != 64 or any(c not in "0123456789abcdef" for c in x)
        for x in feature_snapshot_hashes
    ):
        raise ValueError("run_id and SHA-256 feature snapshot hashes are required")
    if not callable(portfolio_feasibility):
        raise ValueError("a full-book portfolio feasibility callback is required")
    if not isinstance(risk_policy_hash, str) or len(risk_policy_hash) != 64 or any(
        c not in "0123456789abcdef" for c in risk_policy_hash
    ):
        raise ValueError("risk_policy_hash must identify the frozen risk-check implementation")
    if spec.total_timesteps <= 0 or not spec.seeds or not spec.learning_rates:
        raise ValueError("training grid and total_timesteps must be non-empty and positive")
    try:
        from stable_baselines3 import PPO
    except ImportError as exc:
        raise RuntimeError("PPO challenger requires verified exact SB3/Torch pins in VOID's .venv") from exc

    root = Path(output_dir) / run_id
    root.mkdir(parents=True, exist_ok=False)
    artifacts = []
    for learning_rate in spec.learning_rates:
        if learning_rate <= 0:
            raise ValueError("learning rates must be positive")
        for seed in spec.seeds:
            env = PPOBudgetEnv(train_features, train_strategy_returns,
                               portfolio_state=train_portfolio_state, config=env_config,
                               portfolio_feasibility=portfolio_feasibility)
            model = PPO(
                "MlpPolicy", env, device="cpu", seed=seed, learning_rate=learning_rate,
                n_steps=spec.n_steps, batch_size=spec.batch_size,
                policy_kwargs={"net_arch": {"pi": list(spec.hidden_units), "vf": list(spec.hidden_units)}},
                verbose=0,
            )
            model.learn(total_timesteps=spec.total_timesteps)
            stem = f"ppo_lr-{learning_rate:g}_seed-{seed}"
            model_path = root / stem
            model.save(str(model_path))
            model_file = model_path.with_suffix(".zip")
            manifest = {
                "schema_version": 1, "run_id": run_id, "model": model_path.name,
                "model_sha256": hashlib.sha256(model_file.read_bytes()).hexdigest(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "algorithm": "stable_baselines3.PPO", "policy": "MlpPolicy", "device": "cpu",
                "training_partition": "train_only", "seed": seed,
                "learning_rate": learning_rate,
                "training_spec": asdict(spec), "env_config": asdict(env_config),
                "feature_snapshot_hashes": feature_snapshot_hashes,
                "risk_policy_hash": risk_policy_hash,
                "source_commit": "735f467361ab08ecc8e31f1f7e4b42837e48fd25",
                "authority": "challenger_budget_multipliers_only_no_orders",
            }
            manifest_path = root / f"{stem}.json"
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            artifacts.append(manifest_path)
            env.close()
    return artifacts


def select_learning_rate(validation_manifests, validation_features, validation_portfolio_state,
                         validation_returns, *,
                         portfolio_feasibility, risk_policy_hash: str,
                         config: BudgetEnvConfig = BudgetEnvConfig()):
    """Choose a learning rate by median terminal validation equity across five seeds."""
    try:
        from stable_baselines3 import PPO
    except ImportError as exc:
        raise RuntimeError("PPO validation requires the pinned SB3/Torch runtime") from exc
    by_rate: dict[float, dict[int, float]] = {}
    for path in validation_manifests:
        manifest_path = Path(path)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("training_partition") != "train_only":
            raise ValueError("candidate manifest is not marked train_only")
        if manifest.get("risk_policy_hash") != risk_policy_hash:
            raise ValueError("candidate risk policy differs from validation risk policy")
        model_path = _verified_model_path(manifest_path, manifest)
        rate, seed = float(manifest["learning_rate"]), int(manifest["seed"])
        if seed in by_rate.setdefault(rate, {}):
            raise ValueError(f"duplicate validation candidate for learning_rate={rate}, seed={seed}")
        model = PPO.load(model_path, device="cpu")
        trace = evaluate_deterministic(model, validation_features, validation_portfolio_state,
                                       validation_returns,
                                       portfolio_feasibility=portfolio_feasibility, config=config)
        by_rate[rate][seed] = float(trace[-1]["equity"])
    if not by_rate or any(len(seed_scores) != 5 for seed_scores in by_rate.values()):
        raise ValueError("each learning-rate candidate requires exactly five distinct seeds")
    medians = {rate: float(np.median(list(scores.values())))
               for rate, scores in by_rate.items()}
    selected = max(medians, key=lambda rate: (medians[rate], -rate))
    return {"selected_learning_rate": selected, "median_validation_equity": medians[selected],
            "all_median_validation_equity": medians,
            "seed_validation_equity": {rate: scores for rate, scores in by_rate.items()},
            "selection_partition": "inner_validation_only"}


def evaluate_deterministic(model, features, portfolio_state, strategy_returns, *, portfolio_feasibility,
                           config: BudgetEnvConfig = BudgetEnvConfig()):
    """Replay a frozen candidate on one explicitly selected validation/holdout partition."""
    env = PPOBudgetEnv(features, strategy_returns, portfolio_state=portfolio_state, config=config,
                       portfolio_feasibility=portfolio_feasibility)
    observation, _ = env.reset()
    trace = []
    done = False
    while not done:
        action, _ = model.predict(observation, deterministic=True)
        observation, reward, terminated, truncated, info = env.step(action)
        trace.append({**info, "reward": reward})
        done = terminated or truncated
    env.close()
    return trace
