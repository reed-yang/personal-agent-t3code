"""Route registry: which host, provider instance and model each role uses.

The registry is a JSON file, `$PA_CONFIG_DIR/routes.json` by default. Changes go
through `set_role`, which validates the instance against the target host and
appends a record to the change log (`$PA_STATE_DIR/routes.log.jsonl` by default).
There is no automatic fallback between routes.
"""
import json
from pathlib import Path

from .paths import read_json, write_atomic

# "chores": scheduled chore workflows; "reporting": report and checkpoint threads.
ROLES = ("chores", "reporting")
ROUTE_KEYS = ("host", "instanceId", "model", "options", "caps")


def load(path: Path) -> dict:
    return read_json(Path(path), {"version": 1, "roles": {}})


def validate(registry: dict, instances_by_host: dict[str, list[str]]) -> list[str]:
    problems = []
    for role, route in sorted(registry.get("roles", {}).items()):
        if role not in ROLES:
            problems.append(f"{role}: unknown role")
            continue
        host = route.get("host")
        if host not in instances_by_host:
            problems.append(f"{role}: host {host} has no instance list")
        elif route.get("instanceId") not in instances_by_host[host]:
            problems.append(f"{role}: instance {route.get('instanceId')} not on {host}")
        if not route.get("model"):
            problems.append(f"{role}: model missing")
    return problems


def set_role(path: Path, role: str, route: dict, *, instances_by_host: dict[str, list[str]],
             log_path: Path, now: str) -> dict:
    if role not in ROLES:
        raise ValueError(f"unknown role: {role}")
    route = {k: route.get(k, {} if k in ("options", "caps") else None) for k in ROUTE_KEYS}
    problems = validate({"roles": {role: route}}, instances_by_host)
    if problems:
        raise ValueError("; ".join(problems))
    registry = load(path)
    before = registry.setdefault("roles", {}).get(role)
    registry["roles"][role] = route
    write_atomic(Path(path), json.dumps(registry, indent=2, sort_keys=True) + "\n")
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as f:
        f.write(json.dumps({"at": now, "role": role, "before": before, "after": route}) + "\n")
    return registry
