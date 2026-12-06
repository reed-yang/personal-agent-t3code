import datetime as dt

import pytest

from personal_agent import relay
from personal_agent.t3cli import T3CliError

RUN = "0123456789abcdef0123456789abcdef"  # synthetic, same shape as a T3 run ID
NOW = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.timezone.utc)
DEADLINE = "2026-12-03T11:00:00Z"


def record(run=RUN, version=1, wait="decide", title="Continue the toy run?"):
    return {
        "runId": run, "wait": wait, "reportVersion": version, "workflow": "relay-toy",
        "title": title, "body": "Toy checkpoint body.",
        "choices": [{"value": "Continue", "description": "go on"},
                    {"value": "Revise", "description": "change it"},
                    {"value": "Stop", "description": "end the run"}],
        "recommendation": "Continue", "default": "Nothing happens; the run stops.",
        "deadline": DEADLINE,
    }


def question(run=RUN, wait="decide", version=1):
    return {"runId": run, "name": wait, "askedAt": "2026-12-03T09:59:00Z",
            "request": {"title": "t", "choices": ["Continue", "Revise", "Stop"],
                        "data": {"reportVersion": version, "deadline": DEADLINE}},
            "thread": None}


def show(wait="decide", status="running", detail=None, result=None):
    return {"run": {"runId": RUN, "status": "waiting"},
            "steps": [{"name": "post-decide-v1", "kind": "step", "status": "completed", "attempts": 1,
                       "detail": None, "result": {"sent": True}},
                      {"name": wait, "kind": "ask", "status": status, "attempts": 1,
                       "detail": detail, "result": result}]}


class FakeCli:
    def __init__(self, questions=(), shows=()):
        self.questions_value = list(questions)
        self.shows = list(shows)
        self.signals = []
        self.fail_questions = False

    def questions(self):
        if self.fail_questions:
            raise T3CliError(["workflow", "questions"], 1, "boom")
        return self.questions_value

    def show(self, run_id):
        return self.shows.pop(0) if len(self.shows) > 1 else self.shows[0]

    def signal(self, value, *, run, wait, signal_id):
        self.signals.append((value, run, wait, signal_id))
        return "Delivered."


@pytest.fixture
def ledger(tmp_path):
    return relay.Ledger(tmp_path / "state")


def human(**kw):
    return dict(created_by="user", creation_source="mobile", now=NOW, **kw)


def test_present_claims_once(ledger):
    first = relay.present(ledger, record(), now=NOW)
    assert first["status"] == "presented"
    assert first["html"].endswith(".html") and "Continue the toy run?" in open(first["html"]).read()
    lines = first["question"].splitlines()
    assert lines[0] == "Decision needed: Continue the toy run? (report v1)"
    assert lines[2] == "Options: Continue (go on) / Revise (change it) / Stop (end the run)"
    assert lines[-1] == "Reply with an option name."
    assert relay.present(ledger, record(), now=NOW)["status"] == "duplicate"


def test_second_checkpoint_queues_and_follows(ledger):
    relay.present(ledger, record(), now=NOW)
    other = relay.present(ledger, record(run="r2", title="Second"), now=NOW)
    assert other["status"] == "queued"
    cli = FakeCli([question()], [show(), show(status="completed", result={"choice": "Continue"})])
    out = relay.answer(ledger, cli, choice="continue", reason="ok", **human())
    assert out["status"] == "answered"
    assert out["next"]["status"] == "presented" and out["next"]["runId"] == "r2"


def test_new_version_supersedes(ledger):
    relay.present(ledger, record(), now=NOW)
    assert relay.present(ledger, record(version=2), now=NOW)["status"] == "presented"
    cli = FakeCli([question(version=2)], [show()])
    out = relay.answer(ledger, cli, choice="Stop", reason="", run_id=RUN, wait="decide", version=1, **human())
    assert out["status"] == "stale" and cli.signals == []


def test_answer_signals_once_and_confirms(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue", "reason": "go"})])
    out = relay.answer(ledger, cli, choice="Continue", reason="go", **human())
    assert out["status"] == "answered"
    assert cli.signals == [({"choice": "Continue", "reason": "go"}, RUN, "decide", f"{RUN}:decide:v1")]
    again = relay.answer(ledger, cli, choice="Continue", reason="go", run_id=RUN, wait="decide", version=1, **human())
    assert again["status"] == "duplicate" and len(cli.signals) == 1


def test_answer_after_deadline_is_refused(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show()])
    late = NOW + dt.timedelta(hours=2)
    out = relay.answer(ledger, cli, choice="Continue", reason="", created_by="user",
                       creation_source="mobile", now=late)
    assert out["status"] == "expired" and cli.signals == []


@pytest.mark.parametrize("by,source", [("agent", "mobile"), ("user", "mcp"), ("agent", "provider")])
def test_answer_from_non_human_source_is_refused(ledger, by, source):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show()])
    out = relay.answer(ledger, cli, choice="Continue", reason="", created_by=by,
                       creation_source=source, now=NOW)
    assert out["status"] == "not_human" and cli.signals == []


def test_answered_in_needs_you(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([], [show(status="completed", result={"choice": "Stop"})])
    out = relay.answer(ledger, cli, choice="Continue", reason="", **human())
    assert out["status"] == "answered_elsewhere" and out["choice"] == "Stop" and cli.signals == []


@pytest.mark.parametrize("detail,result,expected", [
    ("timed out", None, "expired"),
    ("withdrawn by t3 workflow withdraw", {"withdrawn": "no longer needed"}, "withdrawn"),
])
def test_timed_out_and_withdrawn(ledger, detail, result, expected):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([], [show(status="completed", detail=detail, result=result)])
    out = relay.answer(ledger, cli, choice="Continue", reason="", **human())
    assert out["status"] == expected and cli.signals == []


def test_not_open_yet(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([], [{"run": {"runId": RUN}, "steps": []}])
    out = relay.answer(ledger, cli, choice="Continue", reason="", **human())
    assert out["status"] == "not_open_yet" and cli.signals == []
    assert relay.status(ledger)["open"][0]["state"] == "presented"


def test_confirm_mismatch_is_conflict(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Stop"})])
    out = relay.answer(ledger, cli, choice="Continue", reason="", **human())
    assert out["status"] == "conflict" and out["choice"] == "Stop"


def test_invalid_choice(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show()])
    out = relay.answer(ledger, cli, choice="Maybe", reason="", **human())
    assert out["status"] == "invalid_choice" and cli.signals == []


def test_cli_failure_is_not_empty(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show()])
    cli.fail_questions = True
    out = relay.answer(ledger, cli, choice="Continue", reason="", **human())
    assert out["status"] == "error" and cli.signals == []
    assert relay.status(ledger)["open"][0]["state"] == "presented"


def test_no_open_checkpoint_reports_the_last_one(ledger):
    relay.present(ledger, record(), now=NOW)
    cli = FakeCli([question()], [show(status="completed", result={"choice": "Continue"})])
    relay.answer(ledger, cli, choice="Continue", reason="", **human())
    out = relay.answer(ledger, cli, choice="Stop", reason="", **human())
    assert out["status"] == "no_open_checkpoint" and out["last"]["state"] == "answered"
    assert len(cli.signals) == 1


def test_reconcile_settles_answers_given_elsewhere(ledger):
    relay.present(ledger, record(), now=NOW)
    relay.present(ledger, record(run="r2", title="Second"), now=NOW)
    cli = FakeCli([], [show(status="completed", result={"choice": "Revise"})])
    settled = relay.reconcile(ledger, cli, now=NOW)
    assert [(s["runId"], s["state"]) for s in settled] == [(RUN, "answered_elsewhere")]
    assert [o["runId"] for o in relay.status(ledger)["open"]] == ["r2"]
    nxt = settled[0]["next"]
    assert (nxt["status"], nxt["runId"]) == ("presented", "r2") and "Second" in nxt["question"]


def test_record_validation(ledger):
    bad = record()
    del bad["choices"]
    with pytest.raises(ValueError):
        relay.present(ledger, bad, now=NOW)


def test_a_report_path_in_the_record_is_never_the_card(ledger, tmp_path):
    # The card is always rendered by the relay into its own folder; a path named by the
    # workflow record is never shown in its place.
    elsewhere = tmp_path / "other.html"
    elsewhere.write_text("<html>x</html>")
    out = relay.present(ledger, {**record(), "reportHtml": str(elsewhere)}, now=NOW)
    assert out["status"] == "presented"
    assert out["html"].startswith(str(ledger.dir)) and "Continue the toy run?" in open(out["html"]).read()


def test_card_html_escapes_the_record(ledger):
    out = relay.present(ledger, record(title="<script>x</script>"), now=NOW)
    page = open(out["html"]).read()
    assert "<script>x</script>" not in page and "&lt;script&gt;" in page
