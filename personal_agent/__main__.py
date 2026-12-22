"""Command-line entry: `pa <command> ...` or `python -m personal_agent <command> ...`."""
import argparse
import sys

from . import cli, improve, setup  # noqa: F401  (register subcommands)
from .registry import COMMANDS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pa", description="Personal agent add-on for T3 Code.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, fn in COMMANDS.items():
        fn(sub.add_parser(name))
    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
