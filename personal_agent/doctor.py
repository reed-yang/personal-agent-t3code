"""Read-only health and capability report for one T3 host.

Reads `t3 --version`, the loopback environment descriptor, named settings,
provider instance names and the managed policy for linked environments.
Optional features are problems only when the caller requires them.
"""
import json
import os
import re
import shlex
from dataclasses import dataclass, field

from . import t3cli
from .hostexec import is_local, run
from .hosts import Host

DESCRIPTOR_PATH = "/.well-known/t3/environment"

# Defaults from T3's settings schema (packages/contracts/src/settings.ts, v0.1.13).
SETTING_DEFAULTS = {
    "workflowsEnabled": False,
    "linkedEnvironmentsEnabled": False,
    "continueThreadsAfterServerUpdate": True,
}
FEATURES = {"workflows": "workflows_enabled", "linked-environments": "linked_environments_enabled"}

# Runs on the host with python3 >= 3.8. A failed read leaves its section empty.
_PROBE = r"""
printf '@@version\n'; (v=$(@T3@ --version 2>/dev/null) && printf '%s\n' "$v" | head -1) || true
port=@PORT@
[ -n "$port" ] || port=$(PA_T3_HOME=@T3HOME@ python3 - <<'PY' 2>/dev/null
import json, os
p = os.path.join(os.path.expanduser(os.environ["PA_T3_HOME"]), "userdata", "server-runtime.json")
print(int(json.load(open(p))["port"]))
PY
) || port=3773
printf '@@descriptor\n'; curl -fsS --max-time 5 "http://127.0.0.1:$port@PATH@" 2>/dev/null || true
printf '\n@@settings\n'
PA_T3_HOME=@T3HOME@ python3 - <<'PY' 2>/dev/null || true
import json, os
p = os.path.join(os.path.expanduser(os.environ["PA_T3_HOME"]), "userdata", "settings.json")
try:
    d = json.load(open(p))
except FileNotFoundError:
    d = {}
out = {k: d[k] if isinstance(d[k], bool) else None for k in (
    "workflowsEnabled", "linkedEnvironmentsEnabled", "continueThreadsAfterServerUpdate") if k in d}
pi = d.get("providerInstances", {})
out["providerInstances"] = sorted(k for k, v in pi.items()
                                  if not (isinstance(v, dict) and v.get("enabled") is False))
print(json.dumps(out))
PY
printf '@@policy\n'
python3 - <<'PY' 2>/dev/null || true
import json, plistlib, sys

def managed_policy():
    if sys.platform != "darwin":
        return json.load(open("/etc/t3code/policy.json"))
    try:
        with open("/Library/Managed Preferences/com.t3tools.t3code.plist", "rb") as f:
            d = plistlib.load(f)
    except FileNotFoundError:
        return json.load(open("/Library/Application Support/T3Code/policy.json"))
    if {k for k in d if not k.startswith(("Payload", "_"))} == {"Forced"}:
        return d["Forced"][0]["mcx_preference_settings"]
    return d

def flags(d, *keys):
    out = {k: v for k, v in d.items() if k in keys}
    if not all(isinstance(v, bool) for v in out.values()):
        raise ValueError
    return out

try:
    d = managed_policy()
except FileNotFoundError:
    d = {}
limits = flags(d.get("limits", {}), "linkedEnvironments")
if limits:
    print(json.dumps({"limits": limits}))
else:
    retired = d.get("settings", {}).get("linkedEnvironmentsEnabled", {})
    print(json.dumps({"settings": {"linkedEnvironmentsEnabled": flags(retired, "locked", "value")}}))
PY
"""


@dataclass
class DoctorReport:
    host: str | None
    t3_version: str | None
    server_version: str | None
    environment_id: str | None
    workflows_enabled: bool | None
    linked_environments_enabled: bool | None
    continue_after_update: bool | None
    provider_instances: list[str] = field(default_factory=list)
    thread_import: bool = False
    problems: list[str] = field(default_factory=list)


def _sections(text: str) -> dict[str, str]:
    out, cur = {}, None
    for line in text.splitlines():
        if line.startswith("@@"):
            cur = line[2:].strip()
            out[cur] = ""
        elif cur:
            out[cur] += line + "\n"
    return {k: v.strip() for k, v in out.items()}


def probe_script(host: Host) -> str:
    # On this machine use the same binary and data directory as every other `t3` call.
    local = is_local(host)
    t3 = shlex.quote(t3cli.t3_bin()) if local else "t3"
    home = host.t3_home or (local and os.environ.get("T3CODE_HOME")) or "~/.t3"
    # Quoted, so a leading "~" reaches python unexpanded and expanduser resolves it.
    return (_PROBE.replace("@PORT@", str(host.port or "")).replace("@PATH@", DESCRIPTOR_PATH)
            .replace("@T3HOME@", shlex.quote(home))
            .replace("@T3@", t3))


def collect(host: Host) -> dict:
    proc = run(host, ["sh", "-c", probe_script(host)], check=False, timeout=60)
    sec = _sections(proc.stdout)

    def parse(s):
        try:
            return json.loads(s) if s else None
        except json.JSONDecodeError:
            return None

    return {"host": host.name, "version": sec.get("version") or None,
            "descriptor": parse(sec.get("descriptor", "")),
            "settings": parse(sec.get("settings", "")), "policy": parse(sec.get("policy", ""))}


def _version_number(text: str | None) -> str | None:
    m = re.search(r"v?(\d+\.\d+\.\d+[^\s]*)", text or "")
    return m.group(1) if m else None


def evaluate(raw: dict, expected_environment_id: str | None,
             require: tuple[str, ...] = ()) -> DoctorReport:
    unknown = [f for f in require if f not in FEATURES]
    if unknown:
        raise ValueError(f"unknown feature: {', '.join(unknown)}; known: {', '.join(FEATURES)}")
    desc = raw.get("descriptor")
    settings = raw.get("settings")
    settings = {**SETTING_DEFAULTS, **settings} if isinstance(settings, dict) else {}

    def flag(key):
        value = settings.get(key)
        return value if isinstance(value, bool) else None

    report = DoctorReport(
        host=raw.get("host"),
        t3_version=_version_number(raw.get("version")),
        server_version=(desc or {}).get("serverVersion"),
        environment_id=(desc or {}).get("environmentId"),
        workflows_enabled=flag("workflowsEnabled"),
        linked_environments_enabled=None,
        continue_after_update=flag("continueThreadsAfterServerUpdate"),
        provider_instances=list(settings.get("providerInstances", [])),
        thread_import=bool(((desc or {}).get("capabilities") or {}).get("threadImport")),
    )
    version = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(report.server_version or report.t3_version or ""))
    if version and tuple(map(int, version.groups())) < (0, 1, 16):
        report.linked_environments_enabled = flag("linkedEnvironmentsEnabled")
    elif version and (policy := raw.get("policy", {})) is not None:
        limits = policy.get("limits", {})
        retired = policy.get("settings", {}).get("linkedEnvironmentsEnabled", {})
        locked_off = retired.get("locked") is True and retired.get("value") is False
        report.linked_environments_enabled = limits.get("linkedEnvironments", not locked_off)
    if desc is None:
        report.problems = ["descriptor-unreachable"]
    elif expected_environment_id and report.environment_id != expected_environment_id:
        report.problems.append("environment-id-mismatch")
    if report.t3_version and report.server_version and report.t3_version != report.server_version:
        report.problems.append("server-version-mismatch")
    for feature in require:
        enabled = getattr(report, FEATURES[feature])
        if not enabled:
            report.problems.append(f"{feature}-{'unknown' if enabled is None else 'disabled'}")
    return report
