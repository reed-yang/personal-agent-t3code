import json
import shlex
from pathlib import Path

import pytest

from personal_agent.doctor import collect, evaluate, probe_script
from personal_agent.hosts import Host

FIX = Path(__file__).parent / "fixtures"
D0113 = json.loads((FIX / "descriptor_0113.json").read_text())
DMAIN = json.loads((FIX / "descriptor_main.json").read_text())
ON = {"workflowsEnabled": True, "linkedEnvironmentsEnabled": True,
      "providerInstances": ["claude_main", "codex_main"]}


def raw(descriptor, version="t3 v0.1.13", settings=ON):
    return {"version": version, "descriptor": descriptor, "settings": settings}


def test_thread_import_false_on_0113():
    assert evaluate(raw(D0113), D0113["environmentId"]).thread_import is False


def test_thread_import_true_on_main():
    r = evaluate(raw(DMAIN, version="t3 v0.1.14-nightly.20261203.5637"), DMAIN["environmentId"])
    assert r.thread_import is True and r.problems == []
    assert r.provider_instances == ["claude_main", "codex_main"]


def test_labs_features_off_are_not_problems_by_default():
    r = evaluate(raw(D0113, settings={}), None)
    assert r.problems == []
    assert (r.workflows_enabled, r.linked_environments_enabled) == (False, False)


def test_required_feature_off_is_a_problem():
    r = evaluate(raw(D0113, settings={}), None, ("workflows",))
    assert r.problems == ["workflows-disabled"]
    both = evaluate(raw(D0113, settings={}), None, ("workflows", "linked-environments"))
    assert both.problems == ["workflows-disabled", "linked-environments-disabled"]
    assert evaluate(raw(D0113), None, ("workflows", "linked-environments")).problems == []


def test_unknown_required_feature():
    with pytest.raises(ValueError, match="unknown feature"):
        evaluate(raw(D0113), None, ("telepathy",))


def test_defaults_follow_t3_schema():
    r = evaluate(raw(D0113, settings={}), None)
    assert (r.workflows_enabled, r.linked_environments_enabled, r.continue_after_update) == (False, False, True)


def test_environment_id_mismatch():
    assert "environment-id-mismatch" in evaluate(raw(D0113), DMAIN["environmentId"]).problems


def test_cli_and_server_version_differ():
    assert "server-version-mismatch" in evaluate(raw(D0113, version="t3 v0.1.12"), None).problems


def test_missing_cli_is_not_a_mismatch():
    assert "server-version-mismatch" not in evaluate(raw(D0113, version=None), None).problems


def test_unreachable_descriptor():
    assert evaluate(raw(None), None).problems == ["descriptor-unreachable"]


def test_probe_uses_the_host_port_home_and_local_binary(monkeypatch):
    monkeypatch.setenv("T3_BIN", "/opt/t3 tools/t3")
    local = probe_script(Host("local", None, "local", "zsh", port=4000, t3_home="~/t3 data"))
    assert f"{shlex.quote('/opt/t3 tools/t3')} --version" in local
    assert "http://127.0.0.1:4000/.well-known/t3/environment" in local
    assert "PA_T3_HOME='~/t3 data' python3" in local
    remote = probe_script(Host("home-mac", None, "home-mac", "zsh"))
    assert "(t3 --version" in remote and ":3773/" in remote and "PA_T3_HOME='~/.t3'" in remote


def test_collect_reads_settings_without_a_server(tmp_path, monkeypatch):
    # No server and no t3 binary: the descriptor is unreachable, the settings still read.
    home = tmp_path / "t3home"
    (home / "userdata").mkdir(parents=True)
    (home / "userdata" / "settings.json").write_text(json.dumps({
        "workflowsEnabled": True,
        "providerInstances": {"codex_main": {"apiKey": "never-read"}, "off": {"enabled": False}}}))
    # A closed loopback port, so no real server answers.
    out = collect(Host("local", None, "local", "zsh", port=9, t3_home=str(home)))
    assert out["version"] is None and out["descriptor"] is None
    assert out["settings"] == {"workflowsEnabled": True, "providerInstances": ["codex_main"]}
    assert "never-read" not in json.dumps(out)
    assert evaluate(out, None).problems == ["descriptor-unreachable"]
