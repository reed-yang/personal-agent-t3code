"""Run commands on a host: directly for "local", through ssh and a login shell otherwise."""
import os
import shlex
import subprocess

from .hosts import Host


def is_local(host: Host) -> bool:
    # PERSONAL_AGENT_SELF names the host this command runs on, so a registry shared
    # between machines can list this machine under its ssh name too.
    return host.ssh == "local" or host.name == os.environ.get("PERSONAL_AGENT_SELF")


def ssh_argv(host: Host, argv: list[str]) -> list[str]:
    if is_local(host):
        return list(argv)
    # ssh joins remote arguments into one string that the remote login shell
    # parses again; pass the whole command as one quoted word.
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            host.ssh, shlex.join([host.shell, "-lc", shlex.join(argv)])]


def run(host: Host, argv: list[str], *, check: bool = True, input: str | None = None,
        timeout: float = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(ssh_argv(host, argv), check=check, input=input, text=True,
                          stdin=None if input is not None else subprocess.DEVNULL,
                          capture_output=True, timeout=timeout)
