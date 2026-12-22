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
# T3 shortens long step results in `workflow show`, which would hide the choice.
REASON_MAX = 2000
# The words around a question, for the Inbox and the cards. Replace entries to use another language.
TEXT = {
    "header": "Decision needed",
    "heading": "Decision needed: {}",
    "title": "{} (report v{})",
    "report": "report v{}",
    "recommendation": "Recommendation: {}",
    "options": "Options: {}",
    "option": "{} ({})",
    "default": "If no reply: {}",
    "deadline": "Deadline: {}",
    "reply": "Reply with an option name.",
    "tap": " You can also tap it on the {}.",
    "recommended": "recommended",
    "none": "none",
    "no_default": "nothing happens after the deadline",
    "cleared": "Handled elsewhere",
}


def _parse(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_time(value: str) -> dt.datetime:
    """Records accepted by v0.1 may lack a time zone. Those are local times."""
    t = _parse(value)
    return t if t.tzinfo else t.astimezone()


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
    if not rec["choices"] or not all(isinstance(c, dict) and c.get("value") and isinstance(c["value"], str)
                                     for c in rec["choices"]):
        raise ValueError("choices must be a non-empty list of {value, description}")
    if not isinstance(rec["deadline"], str) or _parse(rec["deadline"]).tzinfo is None:
        raise ValueError("deadline must include a time zone")


def question_text(rec: dict, card_link: str | None = None) -> str:
    deadline = parse_time(rec["deadline"]).astimezone().strftime("%Y-%m-%d %H:%M")
    options = " / ".join(TEXT["option"].format(c["value"], c["description"]) if c.get("description") else c["value"]
                         for c in rec["choices"])
    return "\n".join([
        TEXT["heading"].format(TEXT["title"].format(rec["title"], rec["reportVersion"])),
        TEXT["recommendation"].format(rec.get("recommendation") or TEXT["none"]),
        TEXT["options"].format(options),
        TEXT["default"].format(rec.get("default") or TEXT["no_default"]),
        TEXT["deadline"].format(deadline),
        TEXT["reply"] + (TEXT["tap"].format(card_link) if card_link else ""),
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
<div class="meta">{e(rec.get('workflow', ''))} · {TEXT['report'].format(rec['reportVersion'])} · {TEXT['deadline'].format(e(deadline))}</div>
{body}
<div class="rec">{TEXT['recommendation'].format(f"<b>{e(rec.get('recommendation') or TEXT['none'])}</b>")}</div>
<ul>{choices}</ul>
<div class="meta">{TEXT['default'].format(e(rec.get('default') or TEXT['no_default']))}</div>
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
        older = "run_id=? AND wait=? AND version<? AND state IN ('presented','queued')"
        # A newer report takes the place of the one on screen. Any other question joins the queue.
        state = "presented" if any(r["state"] == "presented" for r in ledger.rows(older, key)) else "queued"
        db.execute(f"UPDATE checkpoints SET state='superseded', updated_at=? WHERE {older}", (iso(now), *key))
        db.execute("INSERT INTO checkpoints VALUES (?,?,?,?,?,?,?,NULL)",
                   (*key, state, json.dumps(rec, ensure_ascii=False), iso(now), iso(now)))
        promoted = _advance(ledger, now)
        state = ledger.checkpoint(key)["state"]
        if state == "presented":
            return _presented(ledger, rec)
        out = {"status": state, **identity, "next": _presented(ledger, promoted) if promoted else None}
        if state == "queued":
            out["open"] = _summary(ledger.rows("state IN ('presented','answering')")[0])
        return out


def _advance(ledger: Ledger, now: dt.datetime) -> dict | None:
    """Expire overdue questions, then promote the oldest queued one if none is open.

    Runs in the caller's transaction. Expired versions stay in the ledger so that
    older deliveries stay superseded.
    """
    def move(row, state):
        ledger.db.execute("UPDATE checkpoints SET state=?, updated_at=? WHERE run_id=? AND wait=? AND version=?",
                          (state, iso(now), row["run_id"], row["wait"], row["version"]))

    for row in ledger.rows("state IN ('presented','queued')"):
        if now > parse_time(json.loads(row["record"])["deadline"]):
            move(row, "expired")
    queued = ledger.rows("state='queued'")
    if not queued or ledger.rows("state IN ('presented','answering')"):
        return None
    move(queued[0], "presented")
    return json.loads(queued[0]["record"])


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
        promoted = _advance(ledger, now)
        # Render before the commit: a question that cannot be shown must stay queued.
        shown = _presented(ledger, promoted) if promoted else None
    return {**current, "status": state, "state": state, "choice": observed, "updatedAt": iso(now),
            "next": shown}


def closed_outcome(show: dict, wait: str):
    """(state, choice) once the ask named `wait` has closed, None while it is open or not yet asked."""
    step = next((s for s in show.get("steps", []) if s.get("name") == wait and s.get("kind") == "ask"), None)
    if step is None or step.get("status") != "completed":
        return ("closed", None) if (show.get("run") or {}).get("status") in ENDED_RUNS else None
    detail, result = step.get("detail") or "", step.get("result")
    if isinstance(result, dict) and "choice" in result:
        return "answered_elsewhere", result["choice"]
    if detail.startswith("withdrawn by ") or isinstance(result, dict) and "withdrawn" in result:
        return "withdrawn", None
    if "timed out" in detail:
        return "expired", None
    return "closed", None


def answer(ledger: Ledger, cli, *, run_id: str, wait: str, version: int, choice: str, reason: str,
           created_by: str, creation_source: str, now: dt.datetime, sleep=time.sleep) -> dict:
    if created_by != "user" or creation_source not in HUMAN_SOURCES | {CARD_SOURCE}:
        return {"status": "not_human", "createdBy": created_by, "creationSource": creation_source}
    key = run_id, wait, version
    row = ledger.checkpoint(key)
    if row is None:
        return {"status": "no_open_checkpoint"}
    state, summary = row["state"], _summary(row)
    if state == "superseded":
        return {"status": "stale", **summary}
    if state in ("answered", "answered_elsewhere", "conflict"):
        return {"status": "duplicate", **summary}
    if state not in LIVE:
        return {"status": state, **summary}

    rec = json.loads(row["record"])
    canonical = next((c["value"] for c in rec["choices"] if c["value"].lower() == choice.strip().lower()), None)
    if canonical is None:
        return {"status": "invalid_choice", "allowed": [c["value"] for c in rec["choices"]]}
    # An interrupted answer can be repeated: it reuses its signal ID. It cannot be changed.
    if state == "answering" and canonical != summary["choice"]:
        return {"status": "duplicate", **summary}

    try:
        open_q = next((q for q in cli.questions() if q.get("runId") == run_id and q.get("name") == wait), None)
        outcome = None if open_q else closed_outcome(cli.show(run_id), wait)
    except T3CliError as e:
        return {"status": "error", "error": str(e)}
    if outcome is None and now > parse_time(rec["deadline"]) and (open_q or state == "presented"):
        outcome = "expired", None
    if outcome:
        return _settle(ledger, row, outcome, now)
    if open_q is None:
        return {"status": "not_open_yet", **summary}

    open_version = ((open_q.get("request") or {}).get("data") or {}).get("reportVersion")
    if open_version is not None and open_version != version:
        return {"status": "stale", **summary, "openVersion": open_version}

    value = {"choice": canonical, **({"reason": reason[:REASON_MAX]} if reason else {})}
    with ledger.tx() as db:
        claimed = db.execute("UPDATE checkpoints SET state='answering', updated_at=?, answer=?"
                             " WHERE run_id=? AND wait=? AND version=? AND state=?",
                             (iso(now), json.dumps(value), *key, state)).rowcount
    if not claimed:
        return {"status": "duplicate", **summary}
    try:
        cli.signal(value, run=run_id, wait=wait, signal_id=f"{run_id}:{wait}:v{version}")
    except T3CliError as e:
        # The same signal ID makes a retry safe if the signal did land.
        with ledger.tx() as db:
            db.execute("UPDATE checkpoints SET state='presented' WHERE run_id=? AND wait=? AND version=?"
                       " AND state='answering'", key)
        return {"status": "error", "error": str(e)}

    outcome = None
    for attempt in range(CONFIRM_ATTEMPTS):
        try:
            outcome = closed_outcome(cli.show(run_id), wait)
        except T3CliError:
            pass
        if outcome:
            break
        sleep(CONFIRM_DELAY)
    if outcome is None:
        return {"status": "unconfirmed", **summary}
    return _settle(ledger, row, outcome, now)


def reconcile(ledger: Ledger, cli, *, now: dt.datetime) -> list[dict]:
    """Remove closed queued questions before closing the one that can advance the queue."""
    rows = ledger.rows("state='queued'") + ledger.rows("state IN ('presented','answering')")
    if not rows:
        return []
    open_keys = {(q.get("runId"), q.get("name")) for q in cli.questions()}
    settled, failed = [], None
    for row in rows:
        if (row["run_id"], row["wait"]) in open_keys:
            continue
        try:
            outcome = closed_outcome(cli.show(row["run_id"]), row["wait"])
        except T3CliError as e:
            failed = e
            continue
        # A run that never opened its question must not hold up the queue after the deadline.
        if (outcome is None and row["state"] != "answering"
                and now > parse_time(json.loads(row["record"])["deadline"])):
            outcome = "expired", None
        if outcome:
            item = _settle(ledger, row, outcome, now)
            if item.pop("status") != "duplicate":
                settled.append(item)
    # What did settle must still reach the Inbox. The next sweep reports a lasting failure.
    if failed and not settled:
        raise failed
    return settled


def status(ledger: Ledger) -> dict:
    return {"open": [_summary(r) for r in ledger.rows("state IN ('presented','answering','queued')")],
            "recent": [_summary(r) for r in ledger.db.execute(
                "SELECT * FROM checkpoints WHERE state NOT IN ('presented','answering','queued')"
                " ORDER BY updated_at DESC, rowid DESC LIMIT 10").fetchall()]}
