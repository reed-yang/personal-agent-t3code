"""Zero-model checks of `pa-ask` against an isolated T3 server.

Follow CONTRIBUTING.md to load the workflows and run the integration tests.
"""
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from personal_agent.relay import parse_time
from personal_agent.t3cli import run_json, run_text, t3_bin
from tests.iso.test_relay_iso import ISO, ended, pa, show, until

BASE = os.environ.get("PA_ISO_BASE_DIR")
pytestmark = [pytest.mark.iso,
              pytest.mark.skipif(not BASE, reason="needs PA_ISO_BASE_DIR and a running isolated server")]
SESSION = uuid.uuid4().hex[:8]
CHOICES = [{"value": "current", "description": "Keep the current report format."},
           {"value": "legacy", "description": "Go back to the old format."}]


def start(name, minutes=10, default_choice="current", **overrides):
    payload = {"topic": f"iso-{SESSION}-{name}", "title": f"Which report format ({name})?",
               "body": "A test question; nothing changes.", "choices": CHOICES,
               "recommendation": "current", "default": "current is used", "timeoutMinutes": minutes,
               "sink": "file", "outbox": str(Path(BASE) / "outbox"), "t3Bin": t3_bin(), "baseDir": BASE,
               **overrides}
    if default_choice is not None:
        payload["defaultChoice"] = default_choice
    out = run_json(["workflow", "start", "pa-ask", "--key", f"iso-{SESSION}-{name}",
                    "--input", json.dumps(payload), "--json"], base_dir=BASE)
    return out["run"]["runId"], payload["topic"]


def record(topic):
    return run_json(["workflow", "store", "list", f"pa/ask/{topic}", "--json"], base_dir=BASE)


def question_open(run):
    return any(q["runId"] == run and q["name"] == "ask"
               for q in run_json(["workflow", "questions", "--json"], base_dir=BASE))


def withdraw(run, *extra):
    until(lambda: question_open(run))
    run_json(["workflow", "withdraw", "--run", run, "--wait", "ask", *extra, "--json"], base_dir=BASE)


def present(state, run):
    path = Path(BASE) / "outbox" / f"{run}-ask-v1.md"
    until(lambda: path.is_file())
    until(lambda: question_open(run))
    return pa(state, "present", "--record-file", str(path))


def answer(state, run, choice):
    return pa(state, "answer", "--run", run, "--wait", "ask", "--version", "1", "--choice", choice,
              "--reason", "iso test", "--created-by", "user", "--creation-source", "mobile")


def test_answer_is_recorded_once(tmp_path):
    run, topic = start("answer")
    assert present(tmp_path, run)["status"] == "presented"
    assert answer(tmp_path, run, "legacy")["status"] == "answered"
    done = ended(run)
    assert done["run"]["status"] == "completed"
    assert done["run"]["result"]["choice"] == "legacy" and done["run"]["result"]["source"] == "answer"
    again = answer(tmp_path, run, "current")
    assert again["status"] == "duplicate"
    rows = record(topic)
    assert [(r["value"]["choice"], r["value"]["source"]) for r in rows] == [("legacy", "answer")]


def test_withdrawal_never_uses_the_default():
    run, topic = start("withdraw")
    withdraw(run, "--reason", "r" * 9000)  # T3 shortens long step results in `show`.
    result = ended(run)["run"]["result"]
    assert result["source"] == "withdrawn" and result["choice"] is None
    assert [r["value"] for r in record(topic)] == [result]


def test_withdrawal_read_after_deadline(tmp_path):
    # The record step cannot read the run until the CLI is available.
    cli = tmp_path / "t3"
    run, topic = start("retry", minutes=0.2, t3Bin=str(cli))
    withdraw(run)
    paused = ended(run)
    assert paused["run"]["status"] == "paused" and paused["run"]["resumesAt"]
    steps = {s["name"]: s for s in paused["steps"]}
    assert steps["record"]["status"] == "failed" and record(topic) == []
    deadline = parse_time(steps["deadline"]["result"])
    assert parse_time(steps["ask"]["endedAt"]) < deadline
    until(lambda: time.time() > deadline.timestamp())
    # An earlier attempt by v0.1 could have stored the default for this withdrawal.
    old = {"topic": topic, "choice": "current", "source": "default", "runId": run, "at": deadline.isoformat()}
    run_text(["workflow", "store", "set", f"pa/ask/{topic}", json.dumps(old)], base_dir=BASE)
    cli.symlink_to(t3_bin())
    subprocess.run(["zsh", "-f", str(ISO), "restart"], check=True, timeout=120)
    run_json(["workflow", "resume", run, "--json"], base_dir=BASE)
    result = ended(run)["run"]["result"]
    assert result["source"] == "withdrawn" and result["choice"] is None
    assert [r["value"] for r in record(topic)] == [result]


def test_delayed_delivery_uses_remaining_time(tmp_path):
    outbox = tmp_path / "outbox"
    outbox.touch()  # Block the post step until five seconds before the deadline.
    run, _ = start("delayed", minutes=0.6, outbox=str(outbox))
    paused = ended(run)
    assert paused["run"]["status"] == "paused" and paused["steps"][-1]["name"] == "post-ask-v1"
    deadline = parse_time(paused["steps"][0]["result"])
    until(lambda: time.time() >= deadline.timestamp() - 5, timeout=45)
    outbox.unlink()
    run_json(["workflow", "resume", run, "--json"], base_dir=BASE)
    done = ended(run, timeout=60)
    assert done["run"]["result"]["source"] == "default"
    # T3 checks timeouts every 15 seconds. A fresh 36 seconds would exceed this margin.
    ask = next(s for s in done["steps"] if s["kind"] == "ask")
    assert 0 <= (parse_time(ask["endedAt"]) - deadline).total_seconds() < 25


def test_same_topic_keeps_each_run_result(tmp_path):
    first, topic = start("first")
    present(tmp_path, first)
    assert answer(tmp_path, first, "legacy")["status"] == "answered"
    original = ended(first)["run"]["result"]
    second, _ = start("second", topic=topic)
    present(tmp_path, second)
    assert answer(tmp_path, second, "current")["status"] == "answered"
    latest = ended(second)["run"]["result"]
    assert (original["runId"], original["choice"]) == (first, "legacy")
    assert (latest["runId"], latest["choice"]) == (second, "current")
    assert show(first)["run"]["result"] == original
    assert [r["value"] for r in record(topic)] == [latest]


def test_silence_records_the_default(tmp_path):
    run, topic = start("silence", minutes=1)
    present(tmp_path, run)
    done = ended(run, timeout=120)
    assert done["run"]["status"] == "completed"
    assert done["run"]["result"]["source"] == "default" and done["run"]["result"]["choice"] == "current"
    assert answer(tmp_path, run, "legacy")["status"] == "expired"
    assert [r["value"]["source"] for r in record(topic)] == ["default"]


def test_silence_without_default_decides_nothing(tmp_path):
    run, topic = start("nodefault", minutes=1, default_choice=None)
    present(tmp_path, run)
    done = ended(run, timeout=120)
    assert done["run"]["result"]["choice"] is None and done["run"]["result"]["source"] == "default"
    assert not question_open(run)
