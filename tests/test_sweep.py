import datetime as dt
import json

import pytest

from personal_agent import sweep
from personal_agent.t3cli import T3CliError

UTC = dt.timezone.utc
LOCAL = dt.timezone(dt.timedelta(hours=1))
NOW = dt.datetime(2026, 12, 3, 8, 31, tzinfo=LOCAL)
MIN = dt.timedelta(minutes=1)


def utc(t):
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def raw(**kw):
    base = {"at": utc(NOW), "errors": {},
            "doctor": {"problems": [], "serverVersion": "0.1.14", "environmentId": "env-hub"},
            "runs": [], "questions": [], "shows": {}, "agentThreads": {}, "threads": None,
            "reconciled": []}
    base.update(kw)
    return base


def ev(r, previous=None, expected=(), receipts=None, now=NOW, stall=None):
    return sweep.evaluate(r, previous or {}, list(expected), receipts or {}, now=now,
                          stall_minutes=stall or {"default": 120})


def ids(findings):
    return {f["id"] for f in findings}


def by_id(findings, fid):
    return next(f for f in findings if f["id"] == fid)


def run(run_id="r1", status="running", workflow="w"):
    return {"runId": run_id, "workflow": workflow, "title": f"run {run_id}", "status": status,
            "detail": None, "startedAt": utc(NOW - 300 * MIN), "updatedAt": utc(NOW)}


def step(name="s", kind="step", status="running", attempts=1, thread=None, ended=None):
    return {"name": name, "kind": kind, "status": status, "attempts": attempts, "detail": None,
            "threadId": thread, "environmentId": None, "result": None,
            "startedAt": utc(NOW - 200 * MIN), "endedAt": ended}


class FakeCli:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.calls = []

    def _maybe(self, name, value):
        self.calls.append(name)
        if name in self.fail:
            raise T3CliError([name], 1, "boom")
        return value

    def list(self, status=None):
        return self._maybe("list", [run()])

    def questions(self):
        return self._maybe("questions", [])

    def show(self, run_id):
        return self._maybe("show", {"run": run(run_id), "steps": [step()]})

    def threads(self, project_id):
        return self._maybe("threads", [])

    def thread(self, thread_id):
        return self._maybe("thread", {"threadId": thread_id, "status": "running"})


def test_cli_failure_is_a_finding():
    r = sweep.collect(FakeCli(fail={"list"}), projects=[], doctor=None, threads=False)
    assert r["runs"] is None and "workflow-list" in r["errors"]
    findings, state = ev(r)
    f = by_id(findings, "sweep-input-failed:workflow-list")
    assert f["severity"] == "medium" and "boom" in f["summary"]
    # The same failure ten minutes later is no longer a blip.
    later, _ = ev(r, previous=state, now=NOW + 10 * MIN)
    assert by_id(later, "sweep-input-failed:workflow-list")["severity"] == "high"


def test_missed_fixed_time_run():
    expected = [{"id": "daily-brief", "kind": "fixed_time", "time": "08:00", "graceMinutes": 30,
                 "since": "2026-12-02T12:00:00+01:00"}]
    findings, _ = ev(raw(), expected=expected)
    missed = [(f["id"], f["severity"]) for f in findings if f["kind"] == "missed-run"]
    assert missed == [("missed-run:daily-brief:2026-12-03T08:00", "high")]
    receipts = {"daily-brief": [{"dueAt": "2026-12-03T08:00", "at": utc(NOW - MIN)}]}
    assert not [f for f in ev(raw(), expected=expected, receipts=receipts)[0] if f["kind"] == "missed-run"]
    # Inside the grace period nothing is missed yet.
    early, _ = ev(raw(), expected=expected, now=NOW - 2 * MIN)
    assert not [f for f in early if f["kind"] == "missed-run"]


def test_stalled_workflow():
    show = {"run": run(), "steps": [step(name="a", status="completed"), step(name="b")]}
    first, state = ev(raw(runs=[run()], shows={"r1": show}))
    assert "workflow-stalled:r1" not in ids(first)
    second, _ = ev(raw(runs=[run()], shows={"r1": show}), previous=state, now=NOW + 130 * MIN)
    assert by_id(second, "workflow-stalled:r1")["severity"] == "high"
    # Any progress restarts the clock.
    moved = {"run": run(), "steps": [step(name="a", status="completed"), step(name="b", attempts=2)]}
    third, _ = ev(raw(runs=[run()], shows={"r1": moved}), previous=state, now=NOW + 130 * MIN)
    assert "workflow-stalled:r1" not in ids(third)
    # A per-workflow limit overrides the default.
    short, _ = ev(raw(runs=[run()], shows={"r1": show}), previous=state, now=NOW + 3 * MIN,
                  stall={"default": 120, "w": 2})
    assert "workflow-stalled:r1" in ids(short)


@pytest.mark.parametrize("kind", ["ask", "sleep", "queue", "wait"])
def test_waiting_step_is_not_a_stall(kind):
    show = {"run": run(), "steps": [step(name="q", kind=kind)]}
    _, state = ev(raw(runs=[run()], shows={"r1": show}))
    later, _ = ev(raw(runs=[run()], shows={"r1": show}), previous=state, now=NOW + 300 * MIN)
    assert "workflow-stalled:r1" not in ids(later)


def test_agent_thread_activity_is_progress():
    show = {"run": run(), "steps": [step(name="fix", kind="agent", thread="th")]}
    busy = lambda n: {"th": {"threadId": "th", "status": "running", "updatedAt": utc(NOW + n * MIN),  # noqa: E731
                             "itemCount": 10 + n}}
    _, state = ev(raw(runs=[run()], shows={"r1": show}, agentThreads=busy(0)))
    later, _ = ev(raw(runs=[run()], shows={"r1": show}, agentThreads=busy(100)), previous=state,
                  now=NOW + 130 * MIN)
    assert "workflow-stalled:r1" not in ids(later)


def test_paused_run_with_moving_step_thread():
    ended = utc(NOW - 60 * MIN)
    show = {"run": run(status="paused"),
            "steps": [step(name="fix", kind="agent", status="failed", thread="th", ended=ended)]}
    moving = {"th": {"threadId": "th", "status": "running", "updatedAt": utc(NOW - 5 * MIN)}}
    findings, _ = ev(raw(runs=[run(status="paused")], shows={"r1": show}, agentThreads=moving))
    assert by_id(findings, "workflow-pause-diverged:r1")["severity"] == "high"
    assert by_id(findings, "workflow-paused:r1")["severity"] == "medium"
    still = {"th": {"threadId": "th", "status": "failed", "updatedAt": ended}}
    quiet, _ = ev(raw(runs=[run(status="paused")], shows={"r1": show}, agentThreads=still))
    assert "workflow-pause-diverged:r1" not in ids(quiet)


def test_overdue_checkpoint():
    def q(deadline):
        return {"runId": "r3", "name": "decide", "askedAt": utc(NOW - 90 * MIN),
                "request": {"title": "t", "choices": ["A"], "data": {"deadline": deadline}}, "thread": None}
    findings, _ = ev(raw(questions=[q(utc(NOW - 2 * MIN))]))
    assert by_id(findings, "checkpoint-overdue:r3:decide")["severity"] == "high"
    assert "checkpoint-overdue:r3:decide" not in ids(ev(raw(questions=[q(utc(NOW + MIN))]))[0])
    # Just past the deadline T3's own timeout check has not run yet: not stuck.
    assert "checkpoint-overdue:r3:decide" not in ids(ev(raw(questions=[q(utc(NOW - MIN / 2))]))[0])


def test_repeated_thread_failures():
    def th(run_id, status="failed"):
        return {"p": [{"threadId": "t1", "title": "x", "projectId": "p", "status": status,
                       "latestRunId": run_id, "updatedAt": utc(NOW)}]}
    f1, s1 = ev(raw(threads=th("a")))
    f2, s2 = ev(raw(threads=th("a")), previous=s1, now=NOW + 10 * MIN)
    assert "thread-repeated-failures:t1" not in ids(f1) | ids(f2)
    f3, s3 = ev(raw(threads=th("b")), previous=s2, now=NOW + 20 * MIN)
    assert by_id(f3, "thread-repeated-failures:t1")["severity"] == "high"
    # Sweeps that skip the thread lists keep the last thread findings.
    f4, _ = ev(raw(threads=None), previous=s3, now=NOW + 25 * MIN)
    assert "thread-repeated-failures:t1" in ids(f4)
    # Failures older than a day are forgotten.
    f5, _ = ev(raw(threads=th("b", status="completed")), previous=s3, now=NOW + 25 * 60 * MIN)
    assert "thread-repeated-failures:t1" not in ids(f5)


def test_doctor_problems_are_high():
    findings, _ = ev(raw(doctor={"host": "local", "problems": ["descriptor-unreachable"],
                                 "serverVersion": None, "environmentId": None}))
    f = by_id(findings, "doctor:descriptor-unreachable")
    assert f["severity"] == "high" and f["summary"] == "doctor (local): descriptor-unreachable"


def test_workflows_turned_off_are_not_read():
    # Workflows are an optional Labs feature; with them off, the sweep reads no workflow
    # input and reports no failure for it.
    cli = FakeCli(fail={"list", "questions"})
    doctor = lambda: {"problems": [], "workflowsEnabled": False}  # noqa: E731
    r = sweep.collect(cli, projects=[], doctor=doctor, threads=False, reconcile=lambda: 1 / 0)
    assert r["runs"] == [] and r["questions"] == [] and r["errors"] == {} and r["reconciled"] == []
    assert "list" not in cli.calls and "questions" not in cli.calls
    assert not [f for f in ev(r)[0] if f["kind"] == "sweep-input-failed"]
    on = sweep.collect(FakeCli(), projects=[], doctor=lambda: {"problems": [], "workflowsEnabled": True},
                       threads=False)
    assert [x["runId"] for x in on["runs"]] == ["r1"]


def overdue_findings(now=NOW, run_id="r3"):
    q = {"runId": run_id, "name": "decide", "askedAt": utc(now - 90 * MIN),
         "request": {"title": "t", "choices": ["A"], "data": {"deadline": utc(now - 2 * MIN)}}, "thread": None}
    return ev(raw(questions=[q]), now=now)[0]


def test_new_high_findings_alert_once():
    sent = []

    def send(text):
        sent.append(text)
        return {"messageId": f"m{len(sent)}"}

    findings = overdue_findings()
    rec, state = sweep.alert(findings, {}, now=NOW, send=send)
    assert rec["ids"] == ["checkpoint-overdue:r3:decide"] and rec["messageId"] == "m1"
    again, state = sweep.alert(findings, state, now=NOW + 5 * MIN, send=send)
    assert again is None and len(sent) == 1
    assert sent[0].startswith("PA-HEALTH v1")
    body = json.loads(sent[0].split("```json", 1)[1].split("```", 1)[0])
    assert [f["id"] for f in body["new"]] == ["checkpoint-overdue:r3:decide"]


def test_alerts_wait_thirty_minutes_and_retry_failed_sends():
    sent = []
    first = overdue_findings()
    _, state = sweep.alert(first, {}, now=NOW, send=lambda t: sent.append(t) or {})
    both = first + overdue_findings(run_id="r4")
    held, state = sweep.alert(both, state, now=NOW + 10 * MIN, send=lambda t: sent.append(t) or {})
    assert held is None and len(sent) == 1

    def broken(text):
        raise T3CliError(["thread", "send"], 1, "server down")
    failed, state = sweep.alert(both, state, now=NOW + 31 * MIN, send=broken)
    assert "server down" in failed["error"]
    rec, state = sweep.alert(both, state, now=NOW + 36 * MIN, send=lambda t: sent.append(t) or {})
    assert rec["ids"] == ["checkpoint-overdue:r4:decide"] and len(sent) == 2


def test_run_once_writes_heartbeat_last(tmp_path):
    state_dir, config_dir = tmp_path / "state", tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "projects.json").write_text(json.dumps([{"id": "p", "title": "P", "workspaceRoot": "/x"}]))
    doctor = lambda: {"problems": [], "serverVersion": "0.1.14", "environmentId": "env-hub"}  # noqa: E731
    out = sweep.run_once(FakeCli(), state_dir=state_dir, config_dir=config_dir, now=NOW, alerts=False,
                         doctor=doctor)
    beat = json.loads((state_dir / "heartbeat.json").read_text())
    assert beat["sweptAt"] == out["sweptAt"] and beat["findings"] == len(out["findings"])
    assert beat["serverVersion"] == "0.1.14" and beat["environmentId"] == "env-hub"
    assert out["threadsCollected"] is True
    second = sweep.run_once(FakeCli(), state_dir=state_dir, config_dir=config_dir, now=NOW + 5 * MIN,
                            alerts=False, doctor=doctor)
    assert second["threadsCollected"] is False

    def broken():
        raise RuntimeError("probe crashed")
    with pytest.raises(RuntimeError):
        sweep.run_once(FakeCli(), state_dir=state_dir, config_dir=config_dir, now=NOW + 10 * MIN,
                       alerts=False, doctor=broken)
    assert json.loads((state_dir / "heartbeat.json").read_text())["sweptAt"] == second["sweptAt"]


def test_a_checkpoint_presented_by_reconcile_is_sent_to_the_inbox(tmp_path):
    nxt = {"status": "presented", "runId": "r2", "wait": "decide", "version": 1,
           "question": "Second?", "html": "/tmp/card.html"}
    settled = [{"runId": "r1", "wait": "decide", "version": 1, "state": "answered_elsewhere",
                "choice": "Stop", "next": nxt}]
    sent, calls = [], []

    def reconcile():
        calls.append(1)
        return settled
    kw = dict(state_dir=tmp_path / "s", config_dir=tmp_path / "c", doctor=None, reconcile=reconcile)
    report = sweep.run_once(FakeCli(), now=NOW, alerts=False, **kw)
    assert calls == [] and report["announced"] == []
    out = sweep.run_once(FakeCli(), now=NOW, send=lambda t: sent.append(t) or {"messageId": "m1"}, **kw)
    assert len(sent) == 1 and sent[0].startswith("PA-CHECKPOINT-NEXT v1")
    body = json.loads(sent[0].split("```json", 1)[1].split("```", 1)[0])
    assert body["next"] == nxt and body["closed"]["state"] == "answered_elsewhere"
    assert out["announced"] == [{"runId": "r2", "wait": "decide", "version": 1, "messageId": "m1"}]


def test_missing_projects_cache_is_a_finding(tmp_path):
    out = sweep.run_once(FakeCli(), state_dir=tmp_path / "s", config_dir=tmp_path / "c", now=NOW,
                         alerts=False, doctor=None)
    assert "sweep-input-failed:projects" in ids(out["findings"])
