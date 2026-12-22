"""The local `t3` CLI as a typed client. Exit codes are checked before output is parsed,
so a failed command can never be mistaken for an empty result.

The binary is `$T3_BIN`, else `t3` on PATH, else `~/.local/bin/t3` (where the T3
installer puts it). A missing binary is reported as a `T3CliError` like any other
failed command.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


class T3CliError(RuntimeError):
    def __init__(self, args: list[str], returncode: int, stderr: str, stdout: str = ""):
        self.returncode = returncode
        self.output = f"{stdout}\n{stderr}"
        shown = f"{stdout[-150:]}\n{stderr}".strip()[-300:]
        # Name only the subcommand: later arguments can hold the owner's words.
        super().__init__(f"t3 {' '.join(args[:2])}: exit {returncode}: {shown}")


def t3_bin() -> str:
    """The `t3` executable this process uses."""
    explicit = os.environ.get("T3_BIN")
    if explicit:
        return explicit
    found = shutil.which("t3")
    if found:
        return found
    return str(Path.home() / ".local" / "bin" / "t3")


def _argv(args: list[str], base_dir: str | None) -> list[str]:
    argv = [t3_bin(), *args]
    if base_dir:
        argv += ["--base-dir", base_dir]
    return argv


def run_text(args: list[str], *, base_dir: str | None = None, stdin: str | None = None,
             timeout: float = 60) -> str:
    argv = _argv(args, base_dir)
    try:
        p = subprocess.run(argv, input=stdin, text=True, capture_output=True,
                           stdin=None if stdin is not None else subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise T3CliError(args, -1, f"timed out after {timeout}s") from e
    except OSError as e:
        raise T3CliError(args, -1, f"cannot run {argv[0]}: {e.strerror or e}; set T3_BIN") from None
    if p.returncode != 0:
        raise T3CliError(args, p.returncode, p.stderr, p.stdout)
    return p.stdout


def run_json(args: list[str], *, base_dir: str | None = None, stdin: str | None = None,
             timeout: float = 60) -> Any:
    out = run_text(args, base_dir=base_dir, stdin=stdin, timeout=timeout)
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise T3CliError(args, 0, f"unparsable output: {out[:200]!r}") from e


class Workflows:
    """`t3 workflow` subcommands the relay and the sweep use."""

    def __init__(self, base_dir: str | None = None):
        self.base_dir = base_dir

    def questions(self) -> list[dict]:
        return run_json(["workflow", "questions", "--json"], base_dir=self.base_dir)

    def show(self, run_id: str) -> dict:
        return run_json(["workflow", "show", run_id, "--json"], base_dir=self.base_dir)

    def list(self, status: str | None = None) -> list[dict]:
        args = ["workflow", "list", "--json"] + (["--status", status] if status else [])
        return run_json(args, base_dir=self.base_dir)

    def signal(self, value: dict, *, run: str, wait: str, signal_id: str) -> str:
        # `signal` prints text only; the caller confirms with `show`.
        return run_text(["workflow", "signal", json.dumps(value), "--run", run, "--wait", wait,
                         "--id", signal_id], base_dir=self.base_dir).strip()


class Client(Workflows):
    """Workflows plus the thread reads the sweep and the brief use."""

    def card_session(self):
        from .t3rpc import card_session
        return card_session(self.base_dir)

    def threads(self, project_id: str) -> list[dict]:
        # Always a project id: a folder resolves to whichever registered root contains it.
        return run_json(["thread", "list", "--project", project_id, "--json"], base_dir=self.base_dir)

    def thread(self, thread_id: str) -> dict:
        return self.thread_messages(thread_id, 0)["thread"]

    def thread_messages(self, thread_id: str, n: int) -> dict:
        """{"thread", "messages": [{"role", "runId", "text"}], "error"}, newest message last."""
        return run_json(["thread", "show", thread_id, "--messages", str(n), "--json"],
                        base_dir=self.base_dir)


def thread_send(thread_id: str, message: str, *, base_dir: str | None = None) -> dict:
    return run_json(["thread", "send", thread_id, "-", "--json"], base_dir=base_dir, stdin=message)
