"""Subcommand registry shared by the CLI modules."""
COMMANDS = {}


def command(name):
    def register(fn):
        COMMANDS[name] = fn
        return fn
    return register
