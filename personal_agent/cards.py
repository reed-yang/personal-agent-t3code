"""Confirmation cards: each presented checkpoint is also asked as a tappable
question in the card thread, a Plan-mode thread whose agent calls
`request_user_input` and prints one `PA-CARD-ANSWER v1` line (the card thread's
AGENTS.md rules).
Plan mode forbids side effects, so `tick` relays that line through
`relay.answer` with the `card` source and tells the Inbox the result.

T3 does not record who answered a request and the answer line is written by a
model, the same trust the Inbox agent's `createdBy` report already has. Typing
the choice in the Inbox keeps working; a card left pending after its
checkpoint settled is cleared by the card job through T3's local orchestration
RPC (t3rpc.py, an internal T3 interface), which also turns on Plan mode.
"""
import datetime as dt
import fcntl
import json

from . import relay
from .t3cli import T3CliError

CARD = "PA-CARD v1"
ANSWER = "PA-CARD-ANSWER v1"
RESULT = "PA-CARD-RESULT v1"
OPEN = ("sending", "sent", "clearing")
# relay.answer outcomes that leave the checkpoint open for the same answer line.
RETRY = ("error", "not_open_yet")
# A longer question is left out of a card result, whose text stays in the Inbox conversation.
CONTEXT_CHARS = 2000


def _init(ledger: relay.Ledger) -> None:
    ledger.db.execute(
        "CREATE TABLE IF NOT EXISTS cards (run_id TEXT NOT NULL, wait TEXT NOT NULL,"
        " version INTEGER NOT NULL, state TEXT NOT NULL, updated_at TEXT NOT NULL, answer TEXT,"
        " PRIMARY KEY (run_id, wait, version))")


def card_message(rec: dict) -> str:
    recommended = rec.get("recommendation")
    choices = []
    for c in rec["choices"]:
        desc = c.get("description") or ""
        if c["value"] == recommended:
            desc = relay.TEXT["option"].format(desc, relay.TEXT["recommended"]) if desc else relay.TEXT["recommended"]
        choices.append({"value": c["value"], "description": desc})
    deadline = relay.parse_time(rec["deadline"]).astimezone().strftime("%m-%d %H:%M")
    question = "\n".join([
        relay.TEXT["title"].format(rec["title"], rec["reportVersion"]),
        relay.TEXT["default"].format(rec.get("default") or relay.TEXT["no_default"]),
        relay.TEXT["deadline"].format(deadline),
    ])
    body = {"runId": rec["runId"], "wait": rec["wait"], "version": rec["reportVersion"],
            "header": relay.TEXT["header"], "question": question, "choices": choices}
    return f"{CARD} {json.dumps(body, ensure_ascii=False)}"


def _question_context(rec: dict) -> dict:
    """What the question offered, so that the Inbox can answer a note about it. Nothing when it
    is too long, because a shortened option could mislead."""
    context = {k: rec.get(k) for k in ("body", "recommendation", "default")}
    context["choices"] = [{"value": c["value"], "description": c.get("description")}
                          for c in rec["choices"]]
    fits = len(json.dumps(context, ensure_ascii=False)) <= CONTEXT_CHARS
    return {"questionContext": context} if fits else {}


def _marked(messages: list[dict], role: str, marker: str):
    """(message, parsed JSON) for each message of `role` whose text starts with `marker`."""
    for m in messages:
        text = (m.get("text") or "").strip()
        if m.get("role") != role or not text.startswith(marker):
            continue
        try:
            data = json.loads(text[len(marker):].strip())
        except json.JSONDecodeError:
            continue
        # A model wrote the answer line: use it only if it names one card exactly.
        if (isinstance(data, dict) and type(data.get("version")) is int
                and all(isinstance(data.get(k), str) for k in ("runId", "wait"))):
            yield m, data


def _key(data: dict) -> tuple:
    return data["runId"], data["wait"], data["version"]


def _set(ledger: relay.Ledger, key: tuple, state: str, now: dt.datetime, *, only: tuple,
         answer: dict | None = None) -> bool:
    marks = ",".join("?" * len(only))
    with ledger.tx() as db:
        return db.execute(
            f"UPDATE cards SET state=?, updated_at=?, answer=COALESCE(?, answer)"
            f" WHERE run_id=? AND wait=? AND version=? AND state IN ({marks})",
            (state, relay.iso(now), json.dumps(answer, ensure_ascii=False) if answer else None,
             *key, *only)).rowcount == 1


def _forget(ledger: relay.Ledger, key: tuple) -> None:
    """Drop a card that was not delivered, so the next tick sends it."""
    ledger.db.execute("DELETE FROM cards WHERE run_id=? AND wait=? AND version=? AND state='sending'", key)


def _unsent(ledger: relay.Ledger, now: dt.datetime) -> list:
    return [row for row in ledger.db.execute(
        "SELECT c.* FROM checkpoints c LEFT JOIN cards k ON k.run_id=c.run_id AND k.wait=c.wait"
        " AND k.version=c.version WHERE c.state='presented' AND k.run_id IS NULL"
        " ORDER BY c.created_at, c.rowid").fetchall()
        if now <= relay.parse_time(json.loads(row["record"])["deadline"])]


def needs_tick(ledger: relay.Ledger, *, now: dt.datetime) -> bool:
    """False when no card waits to be sent or answered, so the 30 s job can skip `t3`."""
    _init(ledger)
    marks = ",".join("?" * len(OPEN))
    if ledger.db.execute(f"SELECT 1 FROM cards WHERE state IN ({marks})", OPEN).fetchone():
        return True
    return bool(_unsent(ledger, now))


def _plan_mode(call, thread_id, now):
    """T3's apps have no Plan mode switch, and a message typed in the card thread turns it off."""
    call("orchestration.dispatchCommand", {
        "type": "thread.interaction-mode.set", "commandId": f"pa:plan-mode:{thread_id}:{relay.iso(now)}",
        "threadId": thread_id, "interactionMode": "plan"})


def _clear_pending(call, thread_id, stale_keys):
    """Match the card, its turn item and its pending request in one T3 snapshot."""
    view = call("orchestration.getThreadProjection", {"threadId": thread_id})
    keys_by_run = {message["runId"]: _key(card)
                   for message, card in _marked(view["messages"], "user", CARD)
                   if message.get("runId")}
    requests = {r["id"]: r for r in view["runtimeRequests"]
                if r["kind"] == "user_input" and r["status"] == "pending"}
    cleared = set()
    for item in view["turnItems"]:
        key = keys_by_run.get(item["runId"])
        if item["type"] != "user_input_request" or key not in stale_keys:
            continue
        request_id = item["requestId"]
        request = requests.get(request_id)
        if request is None:
            continue
        # T3 deduplicates command IDs and rejects a response to a settled request.
        command = {"commandId": f"pa:clear-card:{thread_id}:{request_id}",
                   "threadId": thread_id, "requestId": request_id}
        if request["responseCapability"]["type"] == "message":
            command["type"] = "thread.user-input.dismiss"
        else:
            command.update(type="runtime-request.respond",
                           answers={q["id"]: relay.TEXT["cleared"] for q in item["questions"]})
        call("orchestration.dispatchCommand", command)
        cleared.add(key)
    return cleared


def tick(ledger: relay.Ledger, cli, **kw) -> dict:
    """One tick at a time. A second caller leaves the work to the one that is running."""
    with (ledger.dir / "cards.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "busy"}
        return _tick(ledger, cli, **kw)


def _tick(ledger: relay.Ledger, cli, *, card_thread: str, show, send, notify,
          now: dt.datetime, messages: int = 20) -> dict:
    """Relay new card answers, send a card for each presented checkpoint, silently clear stale cards.

    `show(thread, n)` returns `t3 thread show --json`; `send(thread, text)` and
    `notify(text)` (to the Inbox) post messages.
    """
    _init(ledger)
    out = {"answers": [], "sent": [], "stale": [], "closed": [], "errors": []}
    # Only the cards sent before this snapshot can be judged by it. Include legacy clearing rows.
    stale_keys = {tuple(row) for row in ledger.db.execute(
        "SELECT k.run_id, k.wait, k.version FROM cards k JOIN checkpoints c USING(run_id,wait,version)"
        " WHERE k.state IN ('sent','clearing') AND c.state NOT IN ('presented','answering','queued')")}
    view = show(card_thread, messages)
    thread, items = view["thread"], view["messages"]

    # A tick that stopped while sending left it open whether the card arrived.
    delivered = {_key(card) for _, card in _marked(items, "user", CARD)}
    for row in ledger.db.execute("SELECT run_id, wait, version FROM cards WHERE state='sending'").fetchall():
        if tuple(row) in delivered:
            _set(ledger, tuple(row), "sent", now, only=("sending",))
        else:
            _forget(ledger, tuple(row))

    for _, data in _marked(items, "assistant", ANSWER):
        key = _key(data)
        if not ledger.db.execute("SELECT 1 FROM cards WHERE run_id=? AND wait=? AND version=?"
                                 " AND state IN ('sent','clearing')", key).fetchone():
            continue
        choice, note, result = data.get("choice"), str(data.get("note") or ""), None
        context = {}
        if isinstance(choice, str) and choice:
            result = relay.answer(ledger, cli, choice=choice, reason=note, created_by="user",
                                  creation_source=relay.CARD_SOURCE, now=now, run_id=key[0],
                                  wait=key[1], version=key[2])
        else:
            row = ledger.checkpoint(key)
            if row is not None and row["state"] in relay.LIVE:
                result = {"status": "no_choice", **relay._summary(row)}
                if note.strip():
                    context = _question_context(json.loads(row["record"]))
        item = {"runId": key[0], "wait": key[1], "version": key[2], "choice": choice,
                "note": note, "result": result}
        if result:
            out["answers"].append(item)
            if result["status"] in RETRY:
                continue
        # Mark the card only now: a tick that stops earlier relays the tap again.
        _set(ledger, key, "answered", now, only=("sent", "clearing"), answer=data)
        if result:
            try:
                notify(f"{RESULT} {json.dumps(item | context, ensure_ascii=False)}")
            except T3CliError as e:
                out["errors"].append(str(e))

    unsent = _unsent(ledger, now)
    if unsent and thread.get("interactionMode") != "plan":
        try:
            with cli.card_session() as call:
                _plan_mode(call, card_thread, now)
        except T3CliError as e:
            out["errors"].append(str(e))
            unsent = []
    for row in unsent:
        key = (row["run_id"], row["wait"], row["version"])
        ledger.db.execute("INSERT INTO cards VALUES (?,?,?,'sending',?,NULL)", (*key, relay.iso(now)))
        try:
            send(card_thread, card_message(json.loads(row["record"])))
        except T3CliError as e:
            _forget(ledger, key)
            out["errors"].append(str(e))
            continue
        _set(ledger, key, "sent", now, only=("sending",))
        out["sent"].append(list(key))

    if stale_keys and thread.get("pendingRequestCount", 0):
        try:
            with cli.card_session() as call:
                cleared = _clear_pending(call, card_thread, stale_keys)
        except T3CliError as e:
            out["errors"].append(str(e))
        else:
            for key in cleared:
                if _set(ledger, key, "closed", now, only=("sent", "clearing")):
                    out["stale"].append(list(key))
    elif thread.get("activeRunId") is None:
        for key in stale_keys:
            if _set(ledger, key, "closed", now, only=("sent", "clearing")):
                out["closed"].append(list(key))
    return out
