import json

import pytest

from personal_agent.routes import ROLES, set_role, validate

INST = {"home-mac": ["claude_main", "codex_main"]}
ROUTE = {"host": "home-mac", "instanceId": "codex_main", "model": "example-model-large",
         "options": {}, "caps": {}}


def reg(tmp_path, roles=None):
    p = tmp_path / "routes.json"
    p.write_text(json.dumps({"version": 1, "roles": roles or {}}))
    return p


def test_registered_roles():
    assert ROLES == ("chores", "reporting")


def test_unknown_role_rejected(tmp_path):
    with pytest.raises(ValueError, match="unknown role"):
        set_role(reg(tmp_path), "pets", ROUTE, instances_by_host=INST,
                 log_path=tmp_path / "l", now="t")


def test_unknown_role_in_registry_reported():
    assert validate({"roles": {"pets": ROUTE}}, INST) == ["pets: unknown role"]


def test_instance_must_exist_on_host():
    bad = {"roles": {"chores": {**ROUTE, "instanceId": "claude_other"}}}
    assert validate(bad, INST) == ["chores: instance claude_other not on home-mac"]


def test_unknown_host_reported():
    bad = {"roles": {"chores": {**ROUTE, "host": "nowhere"}}}
    assert validate(bad, INST) == ["chores: host nowhere has no instance list"]


def test_model_required():
    assert validate({"roles": {"reporting": {**ROUTE, "model": ""}}}, INST) == ["reporting: model missing"]


def test_set_role_rejects_missing_instance(tmp_path):
    with pytest.raises(ValueError, match="claude_other not on home-mac"):
        set_role(reg(tmp_path), "chores", {**ROUTE, "instanceId": "claude_other"},
                 instances_by_host=INST, log_path=tmp_path / "l", now="t")


def test_set_role_appends_log(tmp_path):
    log = tmp_path / "log.jsonl"
    set_role(reg(tmp_path), "chores", ROUTE, instances_by_host=INST, log_path=log,
             now="2026-12-02T00:00:00Z")
    rec = json.loads(log.read_text().splitlines()[-1])
    assert rec["role"] == "chores" and rec["after"]["instanceId"] == "codex_main"
    assert rec["before"] is None and rec["at"] == "2026-12-02T00:00:00Z"


def test_set_role_never_changes_other_roles(tmp_path):
    other = {**ROUTE, "model": "example-model-small"}
    p = reg(tmp_path, {"reporting": other})
    set_role(p, "chores", ROUTE, instances_by_host=INST, log_path=tmp_path / "l", now="t")
    assert json.loads(p.read_text())["roles"]["reporting"] == other


def test_missing_registry_is_empty(tmp_path):
    from personal_agent.routes import load
    assert load(tmp_path / "absent.json") == {"version": 1, "roles": {}}
