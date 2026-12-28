import datetime as dt
import json
from contextlib import contextmanager

import pytest

from personal_agent import cards, relay
from personal_agent.t3cli import T3CliError
from tests.test_relay import NOW, RUN, FakeCli, human, question, record, show

CARD_THREAD = "mcp:launch:cards"
CARD_RUN = "run:thread:cards:ordinal:1"


@pytest.fixture
def ledger(tmp_path):
    return relay.Ledger(tmp_path / "state")


class CardThread:
    """The card thread as `t3 thread show --json` reports it, plus what the add-on sent."""

    def __init__(self):
        self.thread = {"threadId": CARD_THREAD, "status": "completed", "pendingRequestCount": 0,
                       "activeRunId": None, "interactionMode": "plan"}
        self.messages = []
        self.sent = []
        self.notes = []
        self.fail_send = False
        self.requests = []
        self.items = []
        self.commands = []
        self.modes = []
        self.fail_clear = False

    @contextmanager
    def session(self):
        yield self.rpc

    def rpc(self, method, payload):
        assert payload["threadId"] == CARD_THREAD
        if method == "orchestration.getThreadProjection":
            return {"messages": self.messages, "runtimeRequests": self.requests, "turnItems": self.items}
        assert method == "orchestration.dispatchCommand"
        if self.fail_clear:
            raise T3CliError(["card"], 1, "unavailable")
        if payload["type"] == "thread.interaction-mode.set":
            self.thread["interactionMode"] = payload["interactionMode"]
            self.modes.append(payload["commandId"])
            return {"sequence": len(self.modes)}
        request = next(r for r in self.requests if r["id"] == payload["requestId"])
        assert request["status"] == "pending"
        request["status"] = "resolved"
        self.commands.append(payload)
        return {"sequence": len(self.commands)}

    def request(self, request_id, run=CARD_RUN, mode="live", kind="user_input", status="pending"):
        self.requests.append({"id": request_id, "kind": kind, "status": status,
                              "responseCapability": {"type": mode}})
        self.items.append({"runId": run, "type": "user_input_request", "requestId": request_id,
                           "questions": [{"id": "first"}, {"id": "second"}]})

    def show(self, thread_id, n):
        assert thread_id == CARD_THREAD
        return {"thread": self.thread, "messages": self.messages[-n:], "error": None}

    def send(self, thread_id, text):
        if self.fail_send:
            raise T3CliError(["thread", "send"], 1, "server down")
        assert thread_id == CARD_THREAD
        run = f"run:thread:cards:ordinal:{len(self.sent) + 1}"
        self.sent.append(text)
        self.messages.append({"role": "user", "runId": run, "text": text})
        return {"runId": run}

    def notify(self, text):
        self.notes.append(text)

    def answer(self, choice, note="", run=RUN, wait="decide", version=1):
        line = json.dumps({"runId": run, "wait": wait, "version": version, "choice": choice,
                           "note": note}, ensure_ascii=False)
        self.messages.append({"role": "assistant", "runId": CARD_RUN,
                              "text": f"PA-CARD-ANSWER v1 {line}"})

    def waiting_on(self, run_index):
        """The card sent as the run_index-th message (1-based) waits for the user's tap."""
        self.thread.update(status="running", pendingRequestCount=1,
                           activeRunId=f"run:thread:cards:ordinal:{run_index}")


def tick(ledger, thread, cli=None, now=NOW):
    cli = cli or FakeCli([question()], [show()])
    cli.card_session = thread.session
    return cards.tick(ledger, cli, card_thread=CARD_THREAD,
                      show=thread.show, send=thread.send, notify=thread.notify, now=now)


def card_body(text):
    assert text.startswith("PA-CARD v1 ")
    return json.loads(text[len("PA-CARD v1 "):])


def test_card_message_copies_choices_and_marks_the_recommendation():
    body = card_body(cards.card_message(record()))
    assert (body["runId"], body["wait"], body["version"]) == (RUN, "decide", 1)
    assert [c["value"] for c in body["choices"]] == ["Continue", "Revise", "Stop"]
    assert body["choices"][0]["description"] == "go on (recommended)"
    assert body["choices"][2]["description"] == "end the run"
    assert body["header"] == "Decision needed"
    assert body["question"].splitlines()[0] == "Continue the toy run? (report v1)"
    assert "Deadline: " in body["question"]


def test_card_thread_is_put_in_plan_mode_before_a_card_is_sent(ledger):
    thread = CardThread()
    thread.thread["interactionMode"] = "default"
    tick(ledger, thread)
    assert thread.modes == []  # nothing to ask yet
    relay.present(ledger, record(), now=NOW)
    thread.fail_clear = True
    out = tick(ledger, thread)
    assert out["errors"] and thread.sent == [] and cards.needs_tick(ledger, now=NOW)
    thread.fail_clear = False
    out = tick(ledger, thread)
    assert thread.thread["interactionMode"] == "plan" and len(thread.sent) == 1 and out["errors"] == []
    tick(ledger, thread)
    assert len(thread.modes) == 1
    # A message typed in the card thread turns Plan mode off; the next card turns it on again.
    thread.thread["interactionMode"] = "default"
    later = NOW + dt.timedelta(minutes=5)
    relay.present(ledger, record(version=2), now=later)
    tick(ledger, thread, now=later)
    assert len(thread.sent) == 2 and len(set(thread.modes)) == 2


def test_one_card_per_presented_checkpoint(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    relay.present(ledger, record(run="r2", title="Second"), now=NOW)
    assert tick(ledger, thread)["sent"] == [[RUN, "decide", 1]]
    assert tick(ledger, thread)["sent"] == []
    assert len(thread.sent) == 1 and card_body(thread.sent[0])["runId"] == RUN


def test_two_ticks_never_run_at_once(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    inner = []
    show_once = thread.show

    def show_and_tick(*args):
        thread.show = show_once
        inner.append(tick(ledger, thread))
        return show_once(*args)
    thread.show = show_and_tick
    assert tick(ledger, thread)["sent"] == [[RUN, "decide", 1]]
    assert inner == [{"status": "busy"}] and len(thread.sent) == 1


@pytest.mark.parametrize("delivered", [True, False])
def test_an_interrupted_send_is_resolved_later(ledger, delivered):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    send = thread.send

    def killed(*args):
        if delivered:
            send(*args)
        raise KeyboardInterrupt
    thread.send = killed
    with pytest.raises(KeyboardInterrupt):
        tick(ledger, thread)
    thread.send = send
    assert tick(ledger, thread)["sent"] == ([] if delivered else [[RUN, "decide", 1]])
    assert len(thread.sent) == 1
    thread.answer("Continue")
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    assert tick(ledger, thread, cli)["answers"][0]["result"]["status"] == "answered"


def test_an_interrupted_tap_is_relayed_again(ledger, monkeypatch):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.answer("Continue")
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])

    def killed(*_, **__):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(relay, "answer", killed)
        with pytest.raises(KeyboardInterrupt):
            tick(ledger, thread, cli)
    assert tick(ledger, thread, cli)["answers"][0]["result"]["status"] == "answered"
    assert len(cli.signals) == 1


def test_a_failed_notice_does_not_stop_the_tick(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    relay.present(ledger, record("next"), now=NOW)
    tick(ledger, thread)
    thread.answer("Continue")

    def down(text):
        raise T3CliError(["thread", "send"], 1, "server down")
    thread.notify = down
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    out = tick(ledger, thread, cli)
    assert out["errors"] and out["sent"] == [["next", "decide", 1]] and len(cli.signals) == 1


@pytest.mark.parametrize("version", [None, True, 1.9, "1", 0])
def test_a_card_answer_with_an_invalid_version_is_skipped(ledger, version):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.answer("Stop", version=version)
    thread.answer("Continue")
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    assert [a["choice"] for a in tick(ledger, thread, cli)["answers"]] == ["Continue"]


def test_no_card_after_the_deadline(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    assert tick(ledger, thread, now=NOW + dt.timedelta(hours=2))["sent"] == []


def test_a_failed_send_is_retried(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    thread.fail_send = True
    out = tick(ledger, thread)
    assert out["sent"] == [] and out["errors"]
    thread.fail_send = False
    assert tick(ledger, thread)["sent"] == [[RUN, "decide", 1]]


def test_a_card_answer_is_relayed_once(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.answer("Continue", note="fine")
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue", "reason": "fine"})])
    out = tick(ledger, thread, cli)
    assert [a["result"]["status"] for a in out["answers"]] == ["answered"]
    assert cli.signals == [({"choice": "Continue", "reason": "fine"}, RUN, "decide", f"{RUN}:decide:v1")]
    assert len(thread.notes) == 1 and thread.notes[0].startswith("PA-CARD-RESULT v1 ")
    assert json.loads(thread.notes[0][len("PA-CARD-RESULT v1 "):])["result"]["status"] == "answered"
    assert tick(ledger, thread, cli)["answers"] == [] and len(cli.signals) == 1 and len(thread.notes) == 1


def test_an_answer_for_a_card_never_sent_is_ignored(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    thread.answer("Stop", run="someone-else")
    cli = FakeCli([question()], [show()])
    out = tick(ledger, thread, cli)
    assert out["answers"] == [] and cli.signals == [] and thread.notes == []


def test_no_choice_on_a_live_checkpoint_is_reported_without_a_signal(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.answer(None, note="Let me read the report first")
    cli = FakeCli([question()], [show()])
    out = tick(ledger, thread, cli)
    assert out["answers"][0]["result"]["status"] == "no_choice" and cli.signals == []
    assert "Let me read the report first" in thread.notes[0]


@pytest.mark.parametrize("note, body, included", [
    ("What does Revise change?", "Two sources disagree.", True),
    ("  ", "Two sources disagree.", False),
    ("What does Revise change?", "x" * cards.CONTEXT_CHARS, False)])
def test_a_note_without_a_choice_carries_the_question(ledger, note, body, included):
    thread = CardThread()
    rec = {**record(), "body": body}
    relay.present(ledger, rec, now=NOW)
    tick(ledger, thread)
    thread.answer(None, note=note)
    cli = FakeCli([question()], [show()])
    tick(ledger, thread, cli)
    sent = json.loads(thread.notes[0].removeprefix(cards.RESULT))
    assert sent["note"] == note and sent["result"]["state"] == "presented" and cli.signals == []
    if not included:
        assert "questionContext" not in sent
        return
    context = sent["questionContext"]
    assert context["body"] == body and context["recommendation"] == "Continue"
    assert context["choices"] == rec["choices"] and context["default"] == rec["default"]


def test_no_choice_on_a_settled_checkpoint_is_silent(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    typed = FakeCli([question()], [show(status="completed", result={"choice": "Stop"})])
    relay.answer(ledger, typed, choice="Stop", reason="", **human())
    thread.answer(None, note=relay.TEXT["cleared"])
    out = tick(ledger, thread)
    assert out["answers"] == [] and thread.notes == []


def test_a_failed_signal_leaves_the_card_retryable(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.answer("Continue")
    broken = FakeCli([question()], [show()])
    broken.fail_questions = True
    assert tick(ledger, thread, broken)["answers"][0]["result"]["status"] == "error"
    assert not thread.notes  # the next tick tries again
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    assert tick(ledger, thread, cli)["answers"][0]["result"]["status"] == "answered"
    assert len(cli.signals) == 1


@pytest.mark.parametrize("legacy", [False, True])
def test_settled_card_is_cleared_silently_and_retried_on_failure(ledger, legacy):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.waiting_on(1)
    thread.request("card")
    thread.request("dismissible", mode="message")
    thread.request("approval", kind="command")
    thread.request("previously-answered", status="resolved")
    thread.request("other-run", run="other")
    if legacy:
        ledger.db.execute("UPDATE cards SET state='clearing'")
    typed = FakeCli([question()], [show(status="completed", result={"choice": "Stop"})])
    relay.answer(ledger, typed, choice="Stop", reason="", **human())

    thread.fail_clear = True
    assert tick(ledger, thread)["errors"]
    assert cards.needs_tick(ledger, now=NOW)
    thread.fail_clear = False
    cli = FakeCli([], [])
    out = tick(ledger, thread, cli)
    assert out["stale"] == [[RUN, "decide", 1]]
    assert [(c["type"], c["requestId"]) for c in thread.commands] == [
        ("runtime-request.respond", "card"), ("thread.user-input.dismiss", "dismissible")]
    assert thread.commands[0]["answers"] == {"first": relay.TEXT["cleared"], "second": relay.TEXT["cleared"]}
    assert not cards.needs_tick(ledger, now=NOW)
    thread.answer(None, note=relay.TEXT["cleared"])
    assert tick(ledger, thread, cli)["answers"] == []
    assert not cli.signals and not thread.notes


def test_cleanup_does_not_answer_the_replacement_version(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.waiting_on(1)
    thread.request("old")
    relay.present(ledger, record(version=2), now=NOW)
    out = tick(ledger, thread)
    assert out["stale"] == [[RUN, "decide", 1]]
    assert out["sent"] == [[RUN, "decide", 2]]
    thread.waiting_on(2)
    thread.request("replacement", run=thread.thread["activeRunId"])
    assert tick(ledger, thread)["stale"] == []
    assert [c["requestId"] for c in thread.commands] == ["old"]
    assert relay.status(ledger)["open"][0]["version"] == 2
    assert not thread.notes


def test_a_live_pending_card_is_left_alone(ledger):
    thread = CardThread()
    relay.present(ledger, record(), now=NOW)
    tick(ledger, thread)
    thread.waiting_on(1)
    out = tick(ledger, thread)
    assert out["stale"] == [] and out["closed"] == [] and thread.notes == [] and not thread.commands


def test_idle_needs_no_tick(ledger):
    assert not cards.needs_tick(ledger, now=NOW)
    relay.present(ledger, record(), now=NOW)
    assert cards.needs_tick(ledger, now=NOW)


def test_question_names_the_card_thread(ledger):
    ledger.card_link = "[confirmation card](t3-thread://v2/env/thread)"
    out = relay.present(ledger, record(), now=NOW)
    assert "[confirmation card](t3-thread://v2/env/thread)" in out["question"].splitlines()[-1]


def test_card_source_is_accepted_by_the_relay(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    out = relay.answer(ledger, cli, choice="Continue", reason="",
                       **human(creation_source=relay.CARD_SOURCE))
    assert out["status"] == "answered"
