"""Host registry: which machines the add-on talks to, and how.

Without a registry file the add-on knows one host, `local`: the machine it runs
on. More hosts go in `$PA_CONFIG_DIR/hosts.json`:

    {"local": {"ssh": "local"},
     "home-mac": {"ssh": "home-mac", "shell": "zsh",
                     "environmentId": "...", "port": 3773, "t3Home": "~/.t3"}}

`ssh` is "local" or an ssh destination; `environmentId` (optional) is checked by
`pa doctor` against the host's environment descriptor. Without `port`, the port that
host's T3 server recorded is used.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from . import paths

LOCAL = "local"


class HostConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Host:
    name: str
    environment_id: str | None
    ssh: str  # "local" runs on this machine; otherwise an ssh destination
    shell: str  # login shell used on the remote side ("zsh" or "bash")
    port: int | None = None  # the T3 server's loopback port; None: the one it recorded
    t3_home: str | None = None  # the T3 data directory on that host; None: T3's default


def _host(name: str, entry: dict) -> Host:
    if not isinstance(entry, dict) or not entry.get("ssh"):
        raise HostConfigError(f"host {name!r} needs an \"ssh\" entry (\"local\" or an ssh destination)")
    port = entry.get("port")
    return Host(name, entry.get("environmentId"), entry["ssh"], entry.get("shell", "zsh"),
                None if port is None else int(port), entry.get("t3Home"))


def load_hosts(path: Path | None = None) -> dict[str, Host]:
    """Hosts from `path`, else from `$PA_CONFIG_DIR/hosts.json`, else only the local host."""
    explicit = path is not None
    path = Path(path) if explicit else paths.hosts_file()
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        if explicit:
            raise HostConfigError(f"no host registry at {path}") from None
        return {LOCAL: Host(LOCAL, None, "local", "zsh")}
    except json.JSONDecodeError as e:
        raise HostConfigError(f"{path}: {e}") from None
    if not isinstance(data, dict):
        raise HostConfigError(f"{path}: expected an object of hosts")
    return {name: _host(name, entry) for name, entry in data.items()}


def get_host(name: str, path: Path | None = None) -> Host:
    hosts = load_hosts(path)
    if name not in hosts:
        where = path or paths.hosts_file()
        raise HostConfigError(f"unknown host {name!r}; known: {', '.join(sorted(hosts))} (from {where})")
    return hosts[name]
