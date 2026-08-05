"""Unified command-line entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence

from crispr_drawer import __version__

Handler = Callable[[argparse.Namespace], int]

_MILESTONE_BY_COMMAND = {
    ("genome", "add"): "Milestone 1",
    ("genome", "fetch"): "Milestone 1 after the accession-source ruling",
    ("genome", "list"): "Milestone 1",
    ("genome", "inspect"): "Milestone 1",
    ("genome", "cleanup-staging"): "Milestone 1",
    ("guides", "design"): "Milestone 2",
    ("homarm", "check"): "Milestone 4",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crispr-drawer",
        description="Genome onboarding, CHOPCHOP guide design, and complete-donor Homarm",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    domains = parser.add_subparsers(dest="domain", metavar="DOMAIN")

    genome = domains.add_parser("genome", help="manage the immutable genome registry")
    genome_commands = genome.add_subparsers(dest="command", metavar="COMMAND")
    for command in ("add", "fetch", "list", "inspect", "cleanup-staging"):
        child = genome_commands.add_parser(command)
        child.set_defaults(handler=_pending)

    guides = domains.add_parser("guides", help="design guides with the pinned CHOPCHOP engine")
    guides_commands = guides.add_subparsers(dest="command", metavar="COMMAND")
    guides_commands.add_parser("design").set_defaults(handler=_pending)

    homarm = domains.add_parser("homarm", help="check complete donor terminal placements")
    homarm_commands = homarm.add_subparsers(dest="command", metavar="COMMAND")
    homarm_commands.add_parser("check").set_defaults(handler=_pending)
    return parser


def _pending(args: argparse.Namespace) -> int:
    key = (str(args.domain), str(args.command))
    milestone = _MILESTONE_BY_COMMAND[key]
    print(f"crispr-drawer {key[0]} {key[1]} is not available until {milestone}", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler | None = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
