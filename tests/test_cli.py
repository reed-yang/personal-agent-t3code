"""The `pa` commands end to end, with temporary config and state and no T3 server."""
import json

import pytest

from personal_agent import doctor, paths
from personal_agent.__main__ import main
from tests.test_relay import NOW, RUN, record

ENV_ID = "00000000-0000-4000-8000-000000000001"


def out_json(capsys):
    return json.loads(capsys.readouterr().out)


def fake_doctor(monkeypatch, settings):
    raw = {"host": "local", "version": "t3 v0.1.14",
           "descriptor": {"environmentId": ENV_ID, "serverVersion": "0.1.14"}, "settings": settings}
    monkeypatch.setattr(doctor, "collect", lambda host: {**raw, "host": host.name})


def test_help_lists_the_commands(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    text = capsys.readouterr().out
    for name in ("doctor", "routes", "relay", "projects", "sweep", "brief", "improve"):
        assert name in text


def test_relay_refuses_the_card_source(capsys):
    main(["relay", "answer", "--run", RUN, "--wait", "decide", "--version", "1", "--choice", "Continue",
          "--created-by", "user", "--creation-source", "card"])
    assert out_json(capsys)["status"] == "not_human"


def test_relay_present_and_status_use_the_state_dir(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("personal_agent.cli._utcnow", lambda: NOW)
    rec = tmp_path / "record.md"
    rec.write_text("PA-CHECKPOINT v1\n```json\n" + json.dumps(record()) + "\n```\n")
    assert main(["relay", "present", "--record-file", str(rec), "--json"]) == 0
    out = out_json(capsys)
    assert out["status"] == "presented" and out["card"] == {"status": "disabled"}
    assert out["html"].startswith(str(paths.state_dir() / "relay" / "reports"))
    main(["relay", "status"])
    assert [o["runId"] for o in out_json(capsys)["open"]] == [RUN]


def test_cards_stay_off_until_the_inbox_is_recorded(capsys):
    conf = paths.config_dir()
    conf.mkdir(parents=True)
    (conf / "cards.json").write_text(json.dumps({"threadId": "cards", "environmentId": ENV_ID}))
    assert main(["relay", "cards", "--quiet-idle"]) == 0
    assert capsys.readouterr().out == ""


def test_invalid_record(capsys):
    assert main(["relay", "present", "--record", "{}"]) == 1
    assert out_json(capsys)["status"] == "invalid_record"


def test_projects_set_and_show(tmp_path, capsys):
    listing = tmp_path / "projects.json"
    listing.write_text(json.dumps({"projects": [
        {"id": "p1", "title": "Inbox", "workspaceRoot": "/work/inbox"},
        {"id": "p2", "title": "Old", "workspaceRoot": "/work/old", "archivedAt": "2026-01-01T00:00:00Z"}]}))
    assert main(["projects", "set", "--file", str(listing)]) == 0
    assert out_json(capsys) == {"status": "saved", "projects": 1}
    main(["projects", "show"])
    assert out_json(capsys) == [{"id": "p1", "title": "Inbox", "workspaceRoot": "/work/inbox"}]
    listing.write_text("[]")
    assert main(["projects", "set", "--file", str(listing)]) == 1


def test_routes_default_to_config_and_state_dirs(monkeypatch, capsys):
    fake_doctor(monkeypatch, {"providerInstances": ["codex_main"]})
    assert main(["routes", "set", "reporting", "--host", "local", "--instance", "codex_main",
                 "--model", "example-model", "--option", "effort=high", "--cap", "runsPerDay=2"]) == 0
    capsys.readouterr()
    saved = json.loads(paths.routes_file().read_text())["roles"]["reporting"]
    assert saved == {"host": "local", "instanceId": "codex_main", "model": "example-model",
                     "options": {"effort": "high"}, "caps": {"runsPerDay": 2}}
    assert json.loads(paths.routes_log().read_text())["after"] == saved
    assert main(["routes", "check"]) == 0 and capsys.readouterr().out.strip() == "ok"
    assert main(["routes", "set", "reporting", "--host", "local", "--instance", "missing",
                 "--model", "m"]) == 1
    assert "missing not on local" in capsys.readouterr().out


def test_doctor_reports_and_rejects_unknown_hosts(monkeypatch, capsys):
    fake_doctor(monkeypatch, {})
    assert main(["doctor", "--json"]) == 0
    report = out_json(capsys)
    assert report["problems"] == [] and report["workflows_enabled"] is False
    assert main(["doctor", "--require", "workflows"]) == 1
    assert "workflows=off" in capsys.readouterr().out
    assert main(["doctor", "home-mac"]) == 2
    assert "unknown host 'home-mac'" in capsys.readouterr().err


def test_sweep_without_an_inbox_only_reports(monkeypatch, capsys):
    fake_doctor(monkeypatch, {"workflowsEnabled": True})
    assert main(["sweep", "--json"]) == 0
    out = out_json(capsys)
    found = {f["id"] for f in out["findings"]}
    # No t3 binary in unit tests: each failed input is a finding, never an empty result.
    assert {"sweep-input-failed:workflow-list", "sweep-input-failed:projects"} <= found
    assert out["alert"] is None
    beat = json.loads((paths.state_dir() / "heartbeat.json").read_text())
    assert beat["environmentId"] == ENV_ID and beat["ok"] is True


def test_sweep_with_workflows_off_reads_no_workflows(monkeypatch, capsys):
    fake_doctor(monkeypatch, {})
    main(["sweep", "--json", "--no-alert"])
    assert not [f for f in out_json(capsys)["findings"] if f["id"].startswith("sweep-input-failed:workflow")]


def test_brief_writes_html_and_reports_missing_inputs(capsys):
    assert main(["brief", "--json", "--due", "08:00"]) == 0
    b = out_json(capsys)
    assert "improvement" not in b
    assert {h["id"] for h in b["health"]} == {"brief-input-failed:projects", "brief-input-failed:workflow-list"}
    assert b["html"].startswith(str(paths.state_dir() / "brief"))
    assert "<h1>Daily brief</h1>" in open(b["html"]).read()
    assert "receipt" in b and "spend" not in b


def test_brief_skips_workflows_the_last_sweep_found_off(capsys):
    latest = paths.state_dir() / "sweep" / "latest.json"
    latest.parent.mkdir(parents=True)
    latest.write_text(json.dumps({"sweptAt": "2026-12-03T07:00:00Z", "findings": [],
                                  "raw": {"doctor": {"workflowsEnabled": False}}}))
    main(["brief", "--json"])
    b = out_json(capsys)
    assert {h["id"] for h in b["health"]} == {"brief-input-failed:projects"}
    assert b["sweptAt"] == "2026-12-03T07:00:00Z"
