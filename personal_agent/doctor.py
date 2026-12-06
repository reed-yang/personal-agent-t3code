"""Read-only health and capability report for one T3 host.

Reads only: `t3 --version`, the environment descriptor on the host's loopback
port, and a few named keys of `<t3Home>/userdata/settings.json` (provider instance
names, never their config). Changes nothing.

Labs features (Workflows, linked environments) are reported but are problems only
when the caller requires them, for example `pa doctor --require workflows` on a
host that runs checkpoint workflows.
"""
import json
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
# Optional features a caller can require, by the settings key that turns them on.
FEATURES = {"workflows": "workflowsEnabled", "linked-environments": "linkedEnvironmentsEnabled"}

# Runs on the host with any python3 >= 3.8; prints three marked sections.
_PROBE = r"""
printf '@@version\n'; (@T3@ --version 2>/dev/null | head -1) || true
printf '@@descriptor\n'; curl -fsS --max-time 5 @URL@ 2>/dev/null || true
printf '\n@@settings\n'
PA_T3_HOME=@T3HOME@ python3 - <<'PY' 2>/dev/null || true
import json, os
p = os.path.join(os.path.expanduser(os.environ["PA_T3_HOME"]), "userdata", "settings.json")
try:
    d = json.load(open(p))
except Exception:
    d = {}
out = {k: d[k] for k in ("workflowsEnabled", "linkedEnvironmentsEnabled",
                         "continueThreadsAfterServerUpdate") if k in d}
pi = d.get("providerInstances") or {}
out["providerInstances"] = sorted(k for k, v in pi.items()
                                  if not (isinstance(v, dict) and v.get("enabled") is False))
print(json.dumps(out))
PY
"""


@dataclass
class DoctorReport:
    host: str | None
    t3_version: str | None
    server_version: str | None
    environment_id: str | None
    workflows_enabled: bool
    linked_environments_enabled: bool
    continue_after_update: bool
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
    # On this machine use the same binary as every other `t3` call; elsewhere the login shell's.
    t3 = shlex.quote(t3cli.t3_bin()) if is_local(host) else "t3"
    # Quoted, so a leading "~" reaches python unexpanded and expanduser resolves it.
    return (_PROBE.replace("@URL@", shlex.quote(f"http://127.0.0.1:{host.port}{DESCRIPTOR_PATH}"))
            .replace("@T3HOME@", shlex.quote(host.t3_home))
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
            "settings": parse(sec.get("settings", ""))}


def _version_number(text: str | None) -> str | None:
    m = re.search(r"v?(\d+\.\d+\.\d+[^\s]*)", text or "")
    return m.group(1) if m else None


def evaluate(raw: dict, expected_environment_id: str | None,
             require: tuple[str, ...] = ()) -> DoctorReport:
    unknown = [f for f in require if f not in FEATURES]
    if unknown:
        raise ValueError(f"unknown feature: {', '.join(unknown)}; known: {', '.join(FEATURES)}")
    desc = raw.get("descriptor")
    settings = raw.get("settings") or {}
    flag = lambda k: bool(settings.get(k, SETTING_DEFAULTS[k]))  # noqa: E731
    report = DoctorReport(
        host=raw.get("host"),
        t3_version=_version_number(raw.get("version")),
        server_version=(desc or {}).get("serverVersion"),
        environment_id=(desc or {}).get("environmentId"),
        workflows_enabled=flag("workflowsEnabled"),
        linked_environments_enabled=flag("linkedEnvironmentsEnabled"),
        continue_after_update=flag("continueThreadsAfterServerUpdate"),
        provider_instances=list(settings.get("providerInstances", [])),
        thread_import=bool(((desc or {}).get("capabilities") or {}).get("threadImport")),
    )
    if desc is None:
        report.problems = ["descriptor-unreachable"]
        return report
    if expected_environment_id and report.environment_id != expected_environment_id:
        report.problems.append("environment-id-mismatch")
    if report.t3_version and report.server_version and report.t3_version != report.server_version:
        report.problems.append("server-version-mismatch")
    for feature in require:
        if not flag(FEATURES[feature]):
            report.problems.append(f"{feature}-disabled")
    return report
