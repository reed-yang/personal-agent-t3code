import json
from pathlib import Path

from personal_agent import paths


def test_defaults_follow_home(monkeypatch, isolated_env):
    monkeypatch.delenv("PA_CONFIG_DIR")
    monkeypatch.delenv("PA_STATE_DIR")
    home = Path(isolated_env / "home")
    assert paths.config_dir() == home / ".config" / "personal-agent"
    assert paths.state_dir() == home / ".local" / "state" / "personal-agent"
    assert paths.routes_file() == home / ".config" / "personal-agent" / "routes.json"
    assert paths.routes_log() == home / ".local" / "state" / "personal-agent" / "routes.log.jsonl"
    assert paths.hosts_file() == home / ".config" / "personal-agent" / "hosts.json"


def test_environment_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("PA_CONFIG_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("PA_STATE_DIR", str(tmp_path / "s"))
    assert paths.config_dir() == tmp_path / "c" and paths.state_dir() == tmp_path / "s"


def test_missing_files_turn_features_off():
    assert paths.inbox() is None and paths.cards() is None and paths.projects() is None


def test_recorded_files_are_read():
    conf = paths.config_dir()
    conf.mkdir(parents=True)
    inbox = {"projectId": "p", "threadId": "t", "workspaceRoot": "/work/inbox"}
    (conf / "inbox.json").write_text(json.dumps(inbox))
    assert paths.inbox() == inbox


def test_card_link():
    link = paths.card_link({"environmentId": "00000000-0000-4000-8000-000000000001", "threadId": "t1"})
    assert link == "[confirmation card](t3-thread://v2/00000000-0000-4000-8000-000000000001/t1)"


def test_write_atomic_creates_parents(tmp_path):
    target = tmp_path / "a" / "b.json"
    paths.write_atomic(target, "{}")
    assert target.read_text() == "{}" and [p.name for p in target.parent.iterdir()] == ["b.json"]
