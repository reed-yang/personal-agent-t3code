"""Where the add-on keeps its configuration and state on the host it runs on.

Every default location is resolved here: `PA_CONFIG_DIR` (default
`~/.config/personal-agent`) and `PA_STATE_DIR` (default
`~/.local/state/personal-agent`). Nothing is read from the source checkout.
"""
import json
import os
from pathlib import Path


def config_dir() -> Path:
    return Path(os.environ.get("PA_CONFIG_DIR") or Path.home() / ".config" / "personal-agent")


def state_dir() -> Path:
    return Path(os.environ.get("PA_STATE_DIR") or Path.home() / ".local" / "state" / "personal-agent")


def hosts_file() -> Path:
    """Optional host registry; without it the add-on knows only the local host."""
    return config_dir() / "hosts.json"


def routes_file() -> Path:
    return config_dir() / "routes.json"


def routes_log() -> Path:
    return state_dir() / "routes.log.jsonl"


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def inbox() -> dict | None:
    """{"projectId", "threadId", "workspaceRoot"} of the pinned Inbox thread; None before it
    is recorded, which keeps every job from sending anything."""
    return read_json(config_dir() / "inbox.json")


def cards() -> dict | None:
    """{"projectId", "threadId", "environmentId", "workspaceRoot"} of the confirmation card
    thread; None turns cards off."""
    return read_json(config_dir() / "cards.json")


def card_link(conf: dict) -> str:
    return f"[confirmation card](t3-thread://v2/{conf['environmentId']}/{conf['threadId']})"


def projects() -> list[dict] | None:
    """[{"id", "title", "workspaceRoot"}] from `pa projects set`; None before the first set."""
    return read_json(config_dir() / "projects.json")


def write_atomic(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    if mode is not None:
        tmp.chmod(mode)
    os.replace(tmp, path)
