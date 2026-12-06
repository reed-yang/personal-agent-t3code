"""Zero-model checks of `pa-ask` against an isolated T3 server.

Start the server with `host/macos/iso-t3.sh start`, copy `workflows/pa-ask.ts`
into `$PA_ISO_BASE_DIR/workflows/`, then run from the repository root:
    PA_ISO_BASE_DIR=/tmp/pa-iso-t3 uv run --python 3.12 --with pytest pytest tests/iso -m iso
"""
import json
import os
import uuid
from pathlib import Path

import pytest

from personal_agent.t3cli import run_json
from tests.iso.test_relay_iso import ended, pa, question_open, until

BASE = os.environ.get("PA_ISO_BASE_DIR")
pytestmark = [pytest.mark.iso,
              pytest.mark.skipif(not BASE, reason="needs PA_ISO_BASE_DIR and a running isolated server")]
SESSION = uuid.uuid4().hex[:8]
CHOICES = [{"value": "current", "description": "Keep the current report format."},
           {"value": "legacy", "description": "Go back to the old format."}]


def start(name, minutes=10, default_choice="current"):
    payload = {"topic": f"iso-{SESSION}-{name}", "title": f"Which report format ({name})?",
               "body": "A test question; nothing changes.", "choices": CHOICES,
               "recommendation": "current", "default": "current is used", "timeoutMinutes": minutes,
               "sink": "file", "outbox": str(Path(BASE) / "outbox")}
    if default_choice is not None:
        payload["defaultChoice"] = default_choice
    out = run_json(["workflow", "start", "pa-ask", "--key", f"iso-{SESSION}-{name}",
                    "--input", json.dumps(payload), "--json"], base_dir=BASE)
    return out["run"]["runId"], payload["topic"]


def record(topic):
    return run_json(["workflow", "store", "list", f"pa/ask/{topic}", "--json"], base_dir=BASE)


def present(state, run):
    path = Path(BASE) / "outbox" / f"{run}-ask-v1.md"
    until(lambda: path.is_file())
    until(lambda: any(q["runId"] == run and q["name"] == "ask"
                      for q in run_json(["workflow", "questions", "--json"], base_dir=BASE)))
    return pa(state, "present", "--record-file", str(path))


def answer(state, choice, *extra):
    return pa(state, "answer", "--choice", choice, "--reason", "iso test",
              "--created-by", "user", "--creation-source", "mobile", *extra)


def test_answer_is_recorded_once(tmp_path):
    run, topic = start("answer")
    assert present(tmp_path, run)["status"] == "presented"
    assert answer(tmp_path, "legacy")["status"] == "answered"
    done = ended(run)
    assert done["run"]["status"] == "completed"
    assert done["run"]["result"]["choice"] == "legacy" and done["run"]["result"]["source"] == "answer"
    again = answer(tmp_path, "current", "--run", run, "--wait", "ask", "--version", "1")
    assert again["status"] == "duplicate"
    rows = record(topic)
    assert [(r["value"]["choice"], r["value"]["source"]) for r in rows] == [("legacy", "answer")]


def test_silence_records_the_default(tmp_path):
    run, topic = start("silence", minutes=1)
    present(tmp_path, run)
    done = ended(run, timeout=120)
    assert done["run"]["status"] == "completed"
    assert done["run"]["result"]["source"] == "default" and done["run"]["result"]["choice"] == "current"
    assert answer(tmp_path, "legacy")["status"] == "expired"
    assert [r["value"]["source"] for r in record(topic)] == ["default"]


def test_silence_without_default_decides_nothing(tmp_path):
    run, topic = start("nodefault", minutes=1, default_choice=None)
    present(tmp_path, run)
    done = ended(run, timeout=120)
    assert done["run"]["result"]["choice"] is None and done["run"]["result"]["source"] == "default"
    assert not question_open(run)
