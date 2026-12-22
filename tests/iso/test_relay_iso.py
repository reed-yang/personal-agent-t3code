"""Zero-model checks of the relay and `relay-toy` against an isolated T3 server.

Follow CONTRIBUTING.md to load the workflows and run the integration tests.
The `t3` binary is `$T3_BIN` or `t3` on PATH. Config and state are temporary.
"""
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from personal_agent.t3cli import run_json, run_text

BASE = os.environ.get("PA_ISO_BASE_DIR")
pytestmark = [pytest.mark.iso,
              pytest.mark.skipif(not BASE, reason="needs PA_ISO_BASE_DIR and a running isolated server")]
ROOT = Path(__file__).resolve().parents[2]
ISO = ROOT / "host" / "macos" / "iso-t3.sh"
SESSION = uuid.uuid4().hex[:8]


def until(check, timeout=30.0, every=0.5):
    end = time.monotonic() + timeout
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > end:
            raise AssertionError(f"timed out after {timeout}s")
        time.sleep(every)


def outbox() -> Path:
    return Path(BASE) / "outbox"


def start(name, minutes=10):
    payload = {"question": f"Continue the toy run ({name})?", "timeoutMinutes": minutes,
               "sink": "file", "outbox": str(outbox())}
    out = run_json(["workflow", "start", "relay-toy", "--key", f"iso-{SESSION}-{name}",
                    "--input", json.dumps(payload), "--json"], base_dir=BASE)
    return out["run"]["runId"]


def show(run):
    return run_json(["workflow", "show", run, "--json"], base_dir=BASE)


def question_open(run):
    return any(q["runId"] == run and q["name"] == "decide"
               for q in run_json(["workflow", "questions", "--json"], base_dir=BASE))


def acted(run):
    return run_json(["workflow", "store", "list", f"pa/relay-toy/{run}/", "--json"], base_dir=BASE)


def pa(state, *args):
    p = subprocess.run([sys.executable, "-m", "personal_agent", "relay", "--state-dir", str(state),
                        "--base-dir", BASE, *args, "--json"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert p.stdout, p.stderr
    return json.loads(p.stdout)


def present(state, run):
    record = until(lambda: (outbox() / f"{run}-decide-v1.md").is_file() and outbox() / f"{run}-decide-v1.md")
    until(lambda: question_open(run))
    return pa(state, "present", "--record-file", str(record))


def answer(state, run, choice):
    return pa(state, "answer", "--run", run, "--wait", "decide", "--version", "1", "--choice", choice,
              "--reason", "iso test", "--created-by", "user", "--creation-source", "mobile")


def ended(run, timeout=30.0):
    return until(lambda: show(run)["run"]["status"] not in ("running", "waiting") and show(run),
                 timeout=timeout)


def test_answer_completes_and_acts_once(tmp_path):
    run = start("answer")
    assert present(tmp_path, run)["status"] == "presented"
    assert answer(tmp_path, run, "continue")["status"] == "answered"
    done = ended(run)
    assert done["run"]["status"] == "completed" and done["run"]["result"] == {"choice": "Continue"}
    assert [e["value"]["choice"] for e in acted(run)] == ["Continue"]


def test_restart_while_waiting(tmp_path):
    run = start("restart")
    assert present(tmp_path, run)["status"] == "presented"
    subprocess.run(["zsh", "-f", str(ISO), "restart"], check=True, timeout=120,
                   env={**os.environ, "PA_ISO_BASE_DIR": BASE})
    until(lambda: question_open(run), timeout=60)
    assert answer(tmp_path, run, "Revise")["status"] == "answered"
    done = ended(run)
    assert done["run"]["result"] == {"choice": "Revise"}
    assert len(acted(run)) == 1


def test_duplicate_answer(tmp_path):
    run = start("duplicate")
    present(tmp_path, run)
    assert answer(tmp_path, run, "Continue")["status"] == "answered"
    again = answer(tmp_path, run, "Continue")
    assert again["status"] == "duplicate"
    ended(run)
    assert len(acted(run)) == 1


def test_answer_given_elsewhere_first(tmp_path):
    run = start("elsewhere")
    present(tmp_path, run)
    run_text(["workflow", "signal", json.dumps({"choice": "Stop"}), "--run", run, "--wait", "decide",
              "--id", f"iso-{SESSION}-raw"], base_dir=BASE)
    ended(run)
    out = answer(tmp_path, run, "Continue")
    assert out["status"] == "answered_elsewhere" and out["choice"] == "Stop"
    assert [e["value"]["choice"] for e in acted(run)] == ["Stop"]


def test_expiry_authorizes_nothing(tmp_path):
    run = start("expiry", minutes=1)
    present(tmp_path, run)
    done = ended(run, timeout=120)
    assert done["run"]["status"] == "stopped" and "expired" in (done["run"]["detail"] or "")
    assert answer(tmp_path, run, "Continue")["status"] == "expired"
    assert acted(run) == []


def test_cancelled_run_releases_the_next_question(tmp_path):
    first = start("cancel")
    assert present(tmp_path, first)["status"] == "presented"
    second = start("next")
    assert present(tmp_path, second)["status"] == "queued"
    run_json(["workflow", "cancel", first, "--json"], base_dir=BASE)
    until(lambda: not question_open(first))
    closed, = pa(tmp_path, "reconcile")["settled"]
    assert closed["runId"] == first and closed["next"]["runId"] == second
    assert not acted(first)
    assert answer(tmp_path, second, "Stop")["status"] == "answered"


def test_reused_start_key_is_the_same_run():
    first = start("reuse")
    assert start("reuse") == first
