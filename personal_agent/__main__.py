"""Command-line entry: `pa <command> ...` or `python -m personal_agent <command> ...`."""
import argparse
import sys

from . import cli, improve, plugins, setup  # noqa: F401  (register subcommands)
from .registry import COMMANDS


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    installed = [n for n in plugins.names() if n not in COMMANDS]
    if argv and argv[0] in installed:
        return plugins.execute(argv[0], argv[1:])
    parser = argparse.ArgumentParser(prog="pa", description="Personal agent add-on for T3 Code.",
                                     epilog=f"Plugins: {', '.join(installed)}" if installed else None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, fn in COMMANDS.items():
        fn(sub.add_parser(name))
    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
