"""Checkpoint relay between workflow asks and the user's Inbox.

A workflow posts a `PA-CHECKPOINT v1` record to the Inbox and opens `ask`. The
Inbox agent calls `present` (claims the record, renders a card, returns the
question) and, when the user replies, `answer` (checks the reported source, the
deadline, the report version and that the question is still open, signals
once with a stable ID, then confirms with `workflow show`). The SQLite ledger
is the de-duplication record on the reporting side; nothing here treats a
timeout, a withdrawal, a vanished question or `Delivered.` as an answer.
"""
import datetime as dt
import html
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .t3cli import T3CliError

HUMAN_SOURCES = {"web", "mobile"}
# A tap on a confirmation card, reported by the card thread (cards.py). Only
# cards.tick passes it; `pa relay answer` refuses it.
CARD_SOURCE = "card"
LIVE = ("presented", "answering")
ENDED_RUNS = {"completed", "stopped", "skipped", "cancelled", "failed"}
REQUIRED = ("runId", "wait", "reportVersion", "title", "body", "choices", "deadline")
CONFIRM_ATTEMPTS = 6
CONFIRM_DELAY = 0.5
HEADER = "Decision needed"
NO_REPLY = "nothing happens after the deadline"


def parse_time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Ledger:
    # Markdown link to the confirmation card thread, named in each question when cards are on.
    card_link: str | None = None

    def __init__(self, state_dir):
        self.dir = Path(state_dir) / "relay"
        (self.dir / "reports").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.dir / "ledger.sqlite", isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints (run_id TEXT NOT NULL, wait TEXT NOT NULL,"
            " version INTEGER NOT NULL, state TEXT NOT NULL, record TEXT NOT NULL,"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL, answer TEXT,"
            " PRIMARY KEY (run_id, wait, version))")

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def checkpoint(self, key: tuple) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM checkpoints WHERE run_id=? AND wait=? AND version=?",
                               key).fetchone()

    def rows(self, where: str, args=()) -> list[sqlite3.Row]:
        return self.db.execute(f"SELECT * FROM checkpoints WHERE {where} ORDER BY created_at, rowid",
                               args).fetchall()


def _summary(row: sqlite3.Row) -> dict:
    rec = json.loads(row["record"])
    answer = json.loads(row["answer"]) if row["answer"] else {}
    return {"runId": row["run_id"], "wait": row["wait"], "version": row["version"],
            "state": row["state"], "title": rec["title"], "deadline": rec["deadline"],
            "choice": answer.get("choice"), "updatedAt": row["updated_at"]}


def _validate(rec: dict) -> None:
    missing = [k for k in REQUIRED if k not in rec]
    if missing:
        raise ValueError(f"checkpoint record lacks {', '.join(missing)}")
    if type(rec["reportVersion"]) is not int or rec["reportVersion"] < 1:
        raise ValueError("reportVersion must be a positive integer")
    if not rec["choices"] or not all(isinstance(c, dict) and c.get("value") for c in rec["choices"]):
        raise ValueError("choices must be a non-empty list of {value, description}")
    if not isinstance(rec["deadline"], str) or parse_time(rec["deadline"]).tzinfo is None:
        raise ValueError("deadline must include a time zone")


def question_text(rec: dict, card_link: str | None = None) -> str:
    deadline = parse_time(rec["deadline"]).astimezone().strftime("%Y-%m-%d %H:%M")
    options = " / ".join(f"{c['value']} ({c['description']})" if c.get("description") else c["value"]
                         for c in rec["choices"])
    return "\n".join([
        f"{HEADER}: {rec['title']} (report v{rec['reportVersion']})",
        f"Recommendation: {rec.get('recommendation') or 'none'}",
        f"Options: {options}",
        f"If no reply: {rec.get('default') or NO_REPLY}",
        f"Deadline: {deadline}",
        "Reply with an option name." + (f" You can also tap it on the {card_link}." if card_link else ""),
    ])


def _card(rec: dict) -> str:
    e = html.escape
    deadline = parse_time(rec["deadline"]).astimezone().strftime("%Y-%m-%d %H:%M %Z")
    choices = "".join(
        f"<li><b>{e(c['value'])}</b>{' — ' + e(c['description']) if c.get('description') else ''}</li>"
        for c in rec["choices"])
    body = "".join(f"<p>{e(p)}</p>" for p in str(rec["body"]).split("\n\n"))
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(rec['title'])}</title>
<style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#6e6e73;--line:#d2d2d7;--accent:#0a66c2}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1c1c1e;--fg:#f5f5f7;--muted:#a1a1a6;--line:#3a3a3c;--accent:#4ea1ff}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,system-ui,sans-serif;max-width:390px}}
h1{{font-size:18px;margin:0 0 4px}} .meta{{color:var(--muted);font-size:13px;margin-bottom:12px}}
ul{{padding-left:18px}} .rec{{border-left:3px solid var(--accent);padding-left:10px;margin:12px 0}}
</style></head><body>
<h1>{e(rec['title'])}</h1>
<div class="meta">{e(rec.get('workflow', ''))} · report v{rec['reportVersion']} · deadline {e(deadline)}</div>
{body}
<div class="rec">Recommendation: <b>{e(rec.get('recommendation') or 'none')}</b></div>
<ul>{choices}</ul>
<div class="meta">If no reply: {e(rec.get('default') or NO_REPLY)}</div>
</body></html>"""


def _write_card(ledger: Ledger, rec: dict) -> str:
    safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]", "_", str(s))[:80]
    path = ledger.dir / "reports" / f"{safe(rec['runId'])}-{safe(rec['wait'])}-v{rec['reportVersion']}.html"
    path.write_text(_card(rec))
    return str(path)


def _presented(ledger: Ledger, rec: dict) -> dict:
    return {"status": "presented", "runId": rec["runId"], "wait": rec["wait"],
            "version": rec["reportVersion"], "question": question_text(rec, ledger.card_link),
            "html": _write_card(ledger, rec)}


def present(ledger: Ledger, rec: dict, *, now: dt.datetime) -> dict:
    _validate(rec)
    key = (rec["runId"], rec["wait"], rec["reportVersion"])
    identity = {"runId": key[0], "wait": key[1], "version": key[2]}
    with ledger.tx() as db:
        existing = ledger.checkpoint(key)
        if existing:
            return {"status": "duplicate", **identity, "state": existing["state"]}
        if db.execute("SELECT 1 FROM checkpoints WHERE run_id=? AND wait=? AND version>?", key).fetchone():
            return {"status": "stale", **identity}
        db.execute("UPDATE checkpoints SET state='superseded', updated_at=? WHERE run_id=? AND wait=?"
                   " AND version<? AND state IN ('presented','queued')", (iso(now), *key))
        busy = db.execute("SELECT * FROM checkpoints WHERE state IN ('presented','answering')").fetchone()
        state = "queued" if busy else "presented"
        # Keep expired versions in the ledger so older deliveries stay superseded.
        if now > parse_time(rec["deadline"]):
            state = "expired"
        db.execute("INSERT INTO checkpoints VALUES (?,?,?,?,?,?,?,NULL)",
                   (*key, state, json.dumps(rec, ensure_ascii=False), iso(now), iso(now)))
        if state == "queued":
            return {"status": "queued", **identity, "open": _summary(busy)}
        if state == "expired":
            nxt = _advance(ledger, now)
    if state == "expired":
        return {"status": state, **identity, "next": _presented(ledger, nxt) if nxt else None}
    return _presented(ledger, rec)


def _advance(ledger: Ledger, now: dt.datetime) -> dict | None:
    """Promote at most one unexpired question in the caller's transaction."""
    if ledger.db.execute("SELECT 1 FROM checkpoints WHERE state IN ('presented','answering')").fetchone():
        return None
    for row in ledger.rows("state='queued'"):
        rec = json.loads(row["record"])
        expired = now > parse_time(rec["deadline"])
        ledger.db.execute("UPDATE checkpoints SET state=?, updated_at=? WHERE run_id=? AND wait=? AND version=?",
                          ("expired" if expired else "presented", iso(now), row["run_id"], row["wait"], row["version"]))
        if not expired:
            return rec
    return None


def _settle(ledger: Ledger, row: sqlite3.Row, outcome: tuple, now: dt.datetime) -> dict:
    """Apply one observed outcome, whether from an answer, a card or the sweep."""
    state, observed = outcome
    key = row["run_id"], row["wait"], row["version"]
    with ledger.tx() as db:
        current = _summary(ledger.checkpoint(key))
        if current["state"] not in (*LIVE, "queued"):
            return {"status": "duplicate", **current}
        if current["state"] == "answering" and state == "answered_elsewhere":
            state = "answered" if current["choice"] == observed else "conflict"
        db.execute("UPDATE checkpoints SET state=?, updated_at=?, answer=?"
                   " WHERE run_id=? AND wait=? AND version=?",
                   (state, iso(now), json.dumps({"choice": observed}) if observed else None, *key))
        nxt = _advance(ledger, now)
    return {**current, "status": state, "state": state, "choice": observed, "updatedAt": iso(now),
            "next": _presented(ledger, nxt) if nxt else None}


def closed_outcome(show: dict, wait: str):
    """(state, choice) once the ask named `wait` has closed, None while it is open or not yet asked."""
    step = next((s for s in show.get("steps", []) if s.get("name") == wait and s.get("kind") == "ask"), None)
    if step is None or step.get("status") != "completed":
        return ("closed", None) if (show.get("run") or {}).get("status") in ENDED_RUNS else None
    result = step.get("result")
    if isinstance(result, dict) and "choice" in result:
        return "answered_elsewhere", result["choice"]
    if isinstance(result, dict) and "withdrawn" in result:
        return "withdrawn", None
    if "timed out" in (step.get("detail") or ""):
        return "expired", None
    return "closed", None


def _target(ledger: Ledger, run_id, wait, version):
    if run_id is not None:
        where, args = "run_id=?", [run_id]
    else:
        where, args = "state IN ('presented','answering')", []
    if wait is not None:
        where += " AND wait=?"
        args.append(wait)
    if version is not None:
        where += " AND version=?"
        args.append(version)
    rows = ledger.rows(where, args)
    return rows[-1] if rows else None


def answer(ledger: Ledger, cli, *, choice: str, reason: str, created_by: str, creation_source: str,
           now: dt.datetime, run_id: str | None = None, wait: str | None = None,
           version: int | None = None, sleep=time.sleep) -> dict:
    if created_by != "user" or creation_source not in HUMAN_SOURCES | {CARD_SOURCE}:
        return {"status": "not_human", "createdBy": created_by, "creationSource": creation_source}
    row = _target(ledger, run_id, wait, version)
    if row is None:
        last = ledger.db.execute("SELECT * FROM checkpoints ORDER BY updated_at DESC, rowid DESC LIMIT 1"
                                 ).fetchone()
        return {"status": "no_open_checkpoint", "last": _summary(last) if last else None}
    state = row["state"]
    if state == "superseded":
        return {"status": "stale", **_summary(row)}
    if state in ("answering", "answered", "answered_elsewhere", "conflict"):
        return {"status": "duplicate", **_summary(row)}
    if state in ("expired", "withdrawn", "closed", "queued"):
        return {"status": state, **_summary(row)}

    rec = json.loads(row["record"])
    canonical = next((c["value"] for c in rec["choices"] if c["value"].lower() == choice.strip().lower()), None)
    if canonical is None:
        return {"status": "invalid_choice", "allowed": [c["value"] for c in rec["choices"]]}
    run, wait_name, ver = row["run_id"], row["wait"], row["version"]
    if now > parse_time(rec["deadline"]):
        return _settle(ledger, row, ("expired", None), now)

    try:
        open_q = next((q for q in cli.questions() if q.get("runId") == run and q.get("name") == wait_name), None)
        if open_q is None:
            outcome = closed_outcome(cli.show(run), wait_name)
            if outcome is None:
                return {"status": "not_open_yet", **_summary(row)}
            return _settle(ledger, row, outcome, now)
    except T3CliError as e:
        return {"status": "error", "error": str(e)}

    open_version = ((open_q.get("request") or {}).get("data") or {}).get("reportVersion")
    if open_version is not None and open_version != ver:
        return {"status": "stale", **_summary(row), "openVersion": open_version}

    value = {"choice": canonical, **({"reason": reason} if reason else {})}
    with ledger.tx() as db:
        claimed = db.execute("UPDATE checkpoints SET state='answering', updated_at=?, answer=?"
                             " WHERE run_id=? AND wait=? AND version=? AND state='presented'",
                             (iso(now), json.dumps(value), run, wait_name, ver)).rowcount
    if not claimed:
        return {"status": "duplicate", **_summary(row)}
    try:
        cli.signal(value, run=run, wait=wait_name, signal_id=f"{run}:{wait_name}:v{ver}")
    except T3CliError as e:
        # The same signal ID makes a retry safe if the signal did land.
        with ledger.tx() as db:
            db.execute("UPDATE checkpoints SET state='presented' WHERE run_id=? AND wait=? AND version=?"
                       " AND state='answering'", (run, wait_name, ver))
        return {"status": "error", "error": str(e)}

    outcome = None
    for attempt in range(CONFIRM_ATTEMPTS):
        try:
            outcome = closed_outcome(cli.show(run), wait_name)
        except T3CliError:
            outcome = None
        if outcome:
            break
        sleep(CONFIRM_DELAY)
    if outcome is None:
        return {"status": "unconfirmed", **_summary(row)}
    return _settle(ledger, row, outcome, now)


def reconcile(ledger: Ledger, cli, *, now: dt.datetime) -> list[dict]:
    """Remove closed queued questions before closing the one that can advance the queue."""
    rows = ledger.rows("state='queued'") + ledger.rows("state IN ('presented','answering')")
    if not rows:
        return []
    open_keys = {(q.get("runId"), q.get("name")) for q in cli.questions()}
    settled = []
    for row in rows:
        if (row["run_id"], row["wait"]) in open_keys:
            continue
        outcome = closed_outcome(cli.show(row["run_id"]), row["wait"])
        if outcome:
            item = _settle(ledger, row, outcome, now)
            if item.pop("status") != "duplicate":
                settled.append(item)
    return settled


def status(ledger: Ledger) -> dict:
    return {"open": [_summary(r) for r in ledger.rows("state IN ('presented','answering','queued')")],
            "recent": [_summary(r) for r in ledger.db.execute(
                "SELECT * FROM checkpoints WHERE state NOT IN ('presented','answering','queued')"
                " ORDER BY updated_at DESC, rowid DESC LIMIT 10").fetchall()]}
