"""Health sweep of the hub's T3: what needs the user, what stopped moving, what never ran.

`collect` reads T3 through its CLI and records each failed input as an error, never as an
empty result; workflow inputs are skipped when the doctor reports Workflows turned off.
`evaluate` turns one collection plus the previous sweep's state into findings.
`alert` sends new high findings to the Inbox. `run_once` does all three and writes the files.
"""
import datetime as dt
import fcntl
import json
import subprocess
from pathlib import Path
from typing import Callable

from .paths import write_atomic
from .t3cli import T3CliError

WAITING_KINDS = {"ask", "wait", "sleep", "queue"}
INPUT_FAILURE_HIGH = dt.timedelta(minutes=10)
THREAD_FAILURE_WINDOW = dt.timedelta(hours=24)
PAUSE_SLACK = dt.timedelta(minutes=1)
# T3 closes a timed-out ask within ~15 s; one still open a minute later is stuck.
OVERDUE_GRACE = dt.timedelta(minutes=1)
ALERT_GAP = dt.timedelta(minutes=30)
DUE_DAYS_BACK = 2


def _parse(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def _read_jsonl(path: Path) -> list[dict]:
    try:
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except FileNotFoundError:
        return []


def collect(cli, *, projects: list[dict], doctor: Callable[[], dict] | None, threads: bool,
            reconcile: Callable[[], list] | None = None) -> dict:
    errors: dict[str, str] = {}

    def attempt(name, fn, default=None):
        try:
            return fn()
        except (T3CliError, OSError, subprocess.SubprocessError) as e:
            errors[name] = str(e)[:500]
            return default

    raw = {"errors": errors, "doctor": attempt("doctor", doctor) if doctor else None}
    self_env = (raw["doctor"] or {}).get("environmentId")
    # Workflows are an optional Labs feature: when they are off there is nothing to read.
    workflows = (raw["doctor"] or {}).get("workflowsEnabled") is not False
    raw["runs"] = attempt("workflow-list", cli.list) if workflows else []
    raw["questions"] = attempt("workflow-questions", cli.questions) if workflows else []
    raw["shows"], raw["agentThreads"] = {}, {}
    for r in raw["runs"] or []:
        if r.get("status") not in ("running", "paused"):
            continue
        show = attempt(f"workflow-show:{r['runId']}", lambda: cli.show(r["runId"]))
        if show is None:
            continue
        raw["shows"][r["runId"]] = show
        wanted = "running" if r["status"] == "running" else "failed"
        for s in show.get("steps", []):
            tid = s.get("threadId")
            local = s.get("environmentId") in (None, self_env)
            if s.get("kind") == "agent" and s.get("status") == wanted and tid and local:
                thread = attempt(f"thread-show:{tid}", lambda: cli.thread(tid))
                if thread is not None:
                    raw["agentThreads"][tid] = thread
    raw["threads"] = None
    if threads:
        raw["threads"] = {}
        for p in projects:
            listed = attempt(f"thread-list:{p['id']}", lambda: cli.threads(p["id"]))
            if listed is not None:
                raw["threads"][p["id"]] = listed
    raw["reconciled"] = attempt("relay-reconcile", reconcile, []) if reconcile and workflows else []
    return raw


def _signature(show: dict, agent_threads: dict) -> str:
    parts = []
    for s in show.get("steps", []):
        parts.append([s.get("name"), s.get("status"), s.get("attempts")])
        t = agent_threads.get(s.get("threadId") or "")
        if s.get("kind") == "agent" and t:
            parts.append([t.get("updatedAt"), t.get("itemCount")])
    return json.dumps([show.get("run", {}).get("status"), parts])


def _due_times(entry: dict, now: dt.datetime):
    hh, mm = (int(x) for x in entry["time"].split(":"))
    since = _parse(entry["since"])
    grace = dt.timedelta(minutes=entry.get("graceMinutes", 30))
    for back in range(DUE_DAYS_BACK, -1, -1):
        day = (now - dt.timedelta(days=back)).date()
        due = dt.datetime.combine(day, dt.time(hh, mm), tzinfo=now.tzinfo)
        if due >= since and due + grace <= now:
            yield due


def evaluate(raw: dict, previous: dict, expected_runs: list[dict], receipts: dict[str, list[dict]],
             *, now: dt.datetime, stall_minutes: dict[str, float]) -> tuple[list[dict], dict]:
    first_seen = previous.get("firstSeen", {})
    findings: list[dict] = []

    def add(fid, severity, kind, summary, data=None):
        findings.append({"id": fid, "severity": severity, "kind": kind, "summary": summary,
                         "first_seen": first_seen.get(fid, _iso(now)), "data": data or {}})

    for name, error in sorted(raw.get("errors", {}).items()):
        fid = f"sweep-input-failed:{name}"
        since = _parse(first_seen.get(fid)) or now
        add(fid, "high" if now - since >= INPUT_FAILURE_HIGH else "medium", "sweep-input-failed",
            f"{name} failed: {error}")

    doctor = raw.get("doctor") or {}
    for problem in doctor.get("problems", []):
        add(f"doctor:{problem}", "high", "doctor", f"doctor ({doctor.get('host') or 'local'}): {problem}")

    for entry in expected_runs:
        done = {r.get("dueAt") for r in receipts.get(entry["id"], [])}
        for due in _due_times(entry, now):
            key = due.strftime("%Y-%m-%dT%H:%M")
            if key not in done:
                add(f"missed-run:{entry['id']}:{key}", "high", "missed-run",
                    f"{entry['id']} due {key} has no receipt", {"dueAt": key})

    progress = dict(previous.get("progress", {}))
    shows, agent_threads = raw.get("shows", {}), raw.get("agentThreads", {})
    live = set()
    for r in raw.get("runs") or []:
        rid = r["runId"]
        show = shows.get(rid)
        if r.get("status") == "running":
            live.add(rid)
            if show is None:
                continue
            current = [s for s in show.get("steps", []) if s.get("status") == "running"]
            if current and current[-1].get("kind") in WAITING_KINDS:
                progress.pop(rid, None)
                continue
            sig = _signature(show, agent_threads)
            seen = progress.get(rid)
            if not seen or seen["sig"] != sig:
                progress[rid] = {"sig": sig, "since": _iso(now)}
                continue
            limit = stall_minutes.get(r.get("workflow"), stall_minutes.get("default", 120))
            idle = now - _parse(seen["since"])
            if idle >= dt.timedelta(minutes=limit):
                add(f"workflow-stalled:{rid}", "high", "workflow-stalled",
                    f"{r.get('title') or rid}: no progress for {int(idle.total_seconds() // 60)} min",
                    {"workflow": r.get("workflow")})
        elif r.get("status") == "paused":
            add(f"workflow-paused:{rid}", "medium", "workflow-paused",
                f"{r.get('title') or rid} is paused: {r.get('detail') or 'no detail'}")
            for s in (show or {}).get("steps", []):
                t = agent_threads.get(s.get("threadId") or "")
                if s.get("kind") != "agent" or s.get("status") != "failed" or not t:
                    continue
                ended, moved = _parse(s.get("endedAt")), _parse(t.get("updatedAt"))
                if t.get("status") == "running" or (ended and moved and moved > ended + PAUSE_SLACK):
                    add(f"workflow-pause-diverged:{rid}", "high", "workflow-pause-diverged",
                        f"{r.get('title') or rid} is paused at {s.get('name')} but its thread kept working",
                        {"threadId": s.get("threadId")})
                    break
    if raw.get("runs") is not None:
        progress = {k: v for k, v in progress.items() if k in live}

    for q in raw.get("questions") or []:
        deadline = _parse(((q.get("request") or {}).get("data") or {}).get("deadline"))
        if deadline and now - deadline > OVERDUE_GRACE:
            add(f"checkpoint-overdue:{q['runId']}:{q['name']}", "high", "checkpoint-overdue",
                f"question {q['name']} of run {q['runId']} is still open after its deadline")

    failures = {k: list(v) for k, v in previous.get("threadFailures", {}).items()}
    thread_findings = previous.get("threadFindings", [])
    if raw.get("threads") is not None:
        for listed in raw["threads"].values():
            for t in listed:
                if t.get("status") == "failed" and t.get("latestRunId"):
                    seen = failures.setdefault(t["threadId"], [])
                    if all(f["runId"] != t["latestRunId"] for f in seen):
                        seen.append({"runId": t["latestRunId"], "seenAt": _iso(now), "title": t.get("title")})
        failures = {k: [f for f in v if now - _parse(f["seenAt"]) < THREAD_FAILURE_WINDOW]
                    for k, v in failures.items()}
        failures = {k: v for k, v in failures.items() if v}
        thread_findings = [
            {"id": f"thread-repeated-failures:{tid}", "severity": "high", "kind": "thread-repeated-failures",
             "summary": f"{v[-1].get('title') or tid} failed {len(v)} times in 24 h",
             "data": {"runs": [f["runId"] for f in v]}}
            for tid, v in sorted(failures.items()) if len(v) >= 2]
    for f in thread_findings:
        add(f["id"], f["severity"], f["kind"], f["summary"], f["data"])

    state = {k: v for k, v in previous.items()
             if k not in ("firstSeen", "progress", "threadFailures", "threadFindings")}
    state.update(firstSeen={f["id"]: f["first_seen"] for f in findings}, progress=progress,
                 threadFailures=failures, threadFindings=thread_findings)
    return findings, state


def health_message(new: list[dict], high: list[dict], now: dt.datetime) -> str:
    body = {"sweptAt": _iso(now), "openHigh": len(high),
            "new": [{k: f[k] for k in ("id", "severity", "kind", "summary")} for f in new]}
    return f"PA-HEALTH v1\n```json\n{json.dumps(body, ensure_ascii=False, indent=1)}\n```\n"


def alert(findings: list[dict], state: dict, *, now: dt.datetime,
          send: Callable[[str], dict]) -> tuple[dict | None, dict]:
    """Send high findings not yet alerted, at most one Inbox message per ALERT_GAP. A finding
    that clears and comes back is a new incident and alerts again."""
    state = dict(state)
    high = [f for f in findings if f["severity"] == "high"]
    active = {f["id"] for f in high}
    alerted = [i for i in state.get("alerted", []) if i in active]
    state["alerted"] = alerted
    new = [f for f in high if f["id"] not in alerted]
    last = _parse(state.get("lastAlertAt"))
    if not new or (last and now - last < ALERT_GAP):
        return None, state
    record = {"at": _iso(now), "ids": [f["id"] for f in new]}
    try:
        out = send(health_message(new, high, now)) or {}
    except (T3CliError, OSError) as e:
        record["error"] = str(e)[:300]
        return record, state
    record["messageId"] = out.get("messageId")
    state["alerted"] = alerted + record["ids"]
    state["lastAlertAt"] = _iso(now)
    return record, state


def next_message(item: dict) -> str:
    closed = {k: item.get(k) for k in ("runId", "wait", "version", "state", "choice")}
    body = {"closed": closed, "next": item["next"]}
    return f"PA-CHECKPOINT-NEXT v1\n```json\n{json.dumps(body, ensure_ascii=False, indent=1)}\n```\n"


def announce(reconciled: list[dict], send: Callable[[str], dict]) -> list[dict]:
    """Send each checkpoint that reconcile presented to the Inbox. A failed send is kept as an
    error; the checkpoint stays open, gets its card, and the daily brief lists it."""
    out = []
    for item in reconciled:
        nxt = item.get("next")
        if not nxt:
            continue
        record = {k: nxt[k] for k in ("runId", "wait", "version")}
        try:
            record["messageId"] = (send(next_message(item)) or {}).get("messageId")
        except (T3CliError, OSError) as e:
            record["error"] = str(e)[:300]
        out.append(record)
    return out


def run_once(cli, *, state_dir: Path, config_dir: Path, now: dt.datetime, alerts: bool = True,
             threads_every: int = 3, doctor: Callable[[], dict] | None = None,
             send: Callable[[str], dict] | None = None,
             reconcile: Callable[[], list] | None = None) -> dict:
    sweep_dir = Path(state_dir) / "sweep"
    sweep_dir.mkdir(parents=True, exist_ok=True)
    with open(sweep_dir / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = _read_json(sweep_dir / "state.json", {})
        count = previous.get("sweepCount", 0) + 1
        threads = (count - 1) % max(threads_every, 1) == 0
        projects = _read_json(Path(config_dir) / "projects.json", None)
        # A report-only sweep must not settle checkpoints: it could not tell the Inbox about the
        # next one that settling presents.
        notify = alerts and send is not None
        raw = collect(cli, projects=projects or [], doctor=doctor, threads=threads,
                      reconcile=reconcile if notify else None)
        announced = announce(raw["reconciled"], send) if notify else []
        if projects is None:
            raw["errors"]["projects"] = "no projects.json; run `pa projects set`"
        raw["at"] = _iso(now)
        expected = _read_json(Path(config_dir) / "expected-runs.json", [])
        receipts = {e["id"]: _read_jsonl(Path(state_dir) / "receipts" / f"{e['id']}.jsonl")
                    for e in expected}
        settings = _read_json(Path(config_dir) / "sweep.json", {})
        findings, state = evaluate(raw, previous, expected, receipts, now=now,
                                   stall_minutes=settings.get("stallMinutes", {"default": 120}))
        state["sweepCount"] = count
        record = None
        if alerts and send is not None:
            record, state = alert(findings, state, now=now, send=send)
            if record is not None:
                with open(Path(state_dir) / "alerts.jsonl", "a") as f:
                    f.write(json.dumps(record) + "\n")
        high = sum(f["severity"] == "high" for f in findings)
        out = {"sweptAt": _iso(now), "findings": findings, "high": high, "alert": record,
               "announced": announced, "threadsCollected": threads}
        write_atomic(sweep_dir / "latest.json", json.dumps({**out, "raw": raw}, indent=1))
        write_atomic(sweep_dir / "state.json", json.dumps(state, indent=1))
        doctor_raw = raw.get("doctor") or {}
        write_atomic(Path(state_dir) / "heartbeat.json", json.dumps({
            "sweptAt": out["sweptAt"], "ok": high == 0, "findings": len(findings), "high": high,
            "serverVersion": doctor_raw.get("serverVersion"),
            "environmentId": doctor_raw.get("environmentId")}))
        return out
