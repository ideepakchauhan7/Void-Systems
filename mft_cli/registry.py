from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Callable

from .context import Context


Handler = Callable[[Context, argparse.Namespace], dict]


@dataclass(frozen=True)
class CommandSpec:
    path: tuple[str, ...]
    summary: str
    handler: Handler
    effect: str = "read"
    configure: Callable[[argparse.ArgumentParser], None] | None = None


class CommandRegistry:
    def __init__(self) -> None:
        self.commands: dict[tuple[str, str], CommandSpec] = {}

    def register(self, spec: CommandSpec) -> None:
        if spec.path in self.commands:
            raise ValueError(f"duplicate command: {' '.join(spec.path)}")
        if spec.effect not in {"read", "artifact"}:
            raise ValueError("commands may only read or write research artifacts")
        self.commands[spec.path] = spec

    def add_to_parser(self, parser: argparse.ArgumentParser, add_globals: Callable) -> None:
        domains = parser.add_subparsers(dest="domain", required=True, metavar="<domain>")
        branches: dict[tuple[str, ...], object] = {(): domains}
        for spec in self.commands.values():
            if len(spec.path) < 2:
                raise ValueError("command needs a domain and action")
            for depth in range(1, len(spec.path)):
                prefix = spec.path[:depth]
                if prefix not in branches:
                    parent = branches[prefix[:-1]].add_parser(prefix[-1], help=f"{prefix[-1]} commands")
                    branches[prefix] = parent.add_subparsers(
                        dest=f"level_{depth}", required=True, metavar="<action>"
                    )
            leaf = branches[spec.path[:-1]].add_parser(spec.path[-1], help=spec.summary, description=spec.summary)
            add_globals(leaf, suppress_defaults=True)
            if spec.configure:
                spec.configure(leaf)
            leaf.set_defaults(command_spec=spec)
