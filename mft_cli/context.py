from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Context:
    root: Path
    config_path: Path
    env: str | None
    dry_run: bool
    output: str
    verbose: bool
    quiet: bool
    no_color: bool
    run_id: str
    run_dir: Path

    @classmethod
    def from_args(cls, args: object, run_id: str, root: Path = REPO_ROOT, run_root: Path | None = None) -> Context:
        root = root.resolve()
        config = Path(getattr(args, "config"))
        return cls(
            root=root,
            config_path=config if config.is_absolute() else root / config,
            env=getattr(args, "env"),
            dry_run=getattr(args, "dry_run"),
            output=getattr(args, "output"),
            verbose=getattr(args, "verbose"),
            quiet=getattr(args, "quiet"),
            no_color=getattr(args, "no_color"),
            run_id=run_id,
            run_dir=(run_root or root / "runtime/mft/runs") / run_id,
        )
