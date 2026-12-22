import json
import plistlib
import shlex
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from personal_agent import doctor, paths
from personal_agent.__main__ import main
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


DENY = {"limits": {"linkedEnvironments": False}}
LOCKED = {"settings": {"linkedEnvironmentsEnabled": {"locked": True, "value": False}}}


@pytest.mark.parametrize("version, settings, policy, expected", [
    ("0.1.15", {}, {}, False),
    ("0.1.15", ON, DENY, True),
    ("0.1.16", {}, {}, True),
    ("0.1.16", ON, DENY, False),
    ("0.1.16", ON, LOCKED, False),
    ("0.1.16", {}, {"settings": {"linkedEnvironmentsEnabled": {"value": False, "locked": False}}}, True),
    ("0.1.16", {}, dict(LOCKED, limits={"linkedEnvironments": True}), True),
    ("0.1.16-nightly.1", {"linkedEnvironmentsEnabled": False}, {}, True),
    ("0.1.17", None, {}, True),
    ("0.1.16", ON, None, None),
    (None, ON, {}, None),
    ("unknown", ON, {}, None),
])
def test_link_requirements_follow_the_server(version, settings, policy, expected):
    data = dict(raw({"serverVersion": version}, version=None, settings=settings), policy=policy)
    report = evaluate(data, None)
    assert report.linked_environments_enabled is expected
    assert report.problems == []
    suffix = "unknown" if expected is None else "disabled"
    assert evaluate(data, None, ("linked-environments",)).problems == (
        [] if expected else [f"linked-environments-{suffix}"])


def test_invalid_flags_are_not_truthy():
    invalid = {"workflowsEnabled": "false", "linkedEnvironmentsEnabled": 1}
    report = evaluate(raw(D0113, settings=invalid), None)
    assert report.workflows_enabled is report.linked_environments_enabled is None


def test_server_version_takes_precedence_over_cli():
    data = raw({"serverVersion": "0.1.16"}, version="t3 v0.1.15", settings={})
    assert evaluate(data, None).linked_environments_enabled is True
    assert evaluate(raw({}, version="t3 v0.1.16", settings={}), None).linked_environments_enabled is True


def test_unknown_features_in_text_and_json(monkeypatch, capsys):
    from tests.test_cli import fake_doctor, out_json
    fake_doctor(monkeypatch, None)
    assert main(["doctor"]) == 0
    assert "workflows=unknown linkedEnvironments=unknown" in capsys.readouterr().out
    assert main(["doctor", "--json", "--require", "workflows", "--require", "linked-environments"]) == 1
    report = out_json(capsys)
    assert report["workflows_enabled"] is report["linked_environments_enabled"] is None
    assert report["problems"] == ["workflows-unknown", "linked-environments-unknown"]


def test_unknown_workflows_still_read_by_sweep_and_brief(monkeypatch, capsys):
    from tests.test_cli import fake_doctor, out_json
    fake_doctor(monkeypatch, None)
    assert main(["sweep", "--json", "--no-alert"]) == 0
    findings = out_json(capsys)["findings"]
    assert "sweep-input-failed:workflow-list" in {f["id"] for f in findings}
    assert main(["brief", "--json"]) == 0
    health = out_json(capsys)["health"]
    assert "brief-input-failed:workflow-list" in {f["id"] for f in health}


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
    assert "port=4000\n" in local
    assert "PA_T3_HOME='~/t3 data' python3" in local
    monkeypatch.setenv("T3CODE_HOME", "/srv/this-mac")
    remote = probe_script(Host("home-mac", None, "home-mac", "zsh"))
    assert "$(t3 --version" in remote and "PA_T3_HOME='~/.t3'" in remote and "this-mac" not in remote


@pytest.fixture
def servers():
    """Start loopback servers that answer the descriptor request with their own name."""
    running = []

    def start(name):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"environmentId": name}).encode())

            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        return server.server_port
    yield start
    for server in running:
        server.shutdown()
        server.server_close()


def _t3_home(folder, port, **settings):
    (folder / "userdata").mkdir(parents=True)
    (folder / "userdata" / "server-runtime.json").write_text(json.dumps({"port": port}))
    (folder / "userdata" / "settings.json").write_text(json.dumps(settings))
    return str(folder)


def test_the_local_probe_reads_the_server_the_t3_command_uses(tmp_path, monkeypatch, servers):
    other, home = servers("other"), _t3_home(tmp_path / "t3 home", servers("mine"), workflowsEnabled=True)
    monkeypatch.setenv("T3CODE_HOME", home)
    data = collect(Host("local", None, "local", "zsh"))
    assert data["descriptor"] == {"environmentId": "mine"} and data["settings"]["workflowsEnabled"] is True
    # A port in hosts.json is used as written.
    assert collect(Host("local", None, "local", "zsh", port=other))["descriptor"] == {"environmentId": "other"}


def test_sweep_base_dir_also_selects_the_probed_server(tmp_path, monkeypatch, capsys, servers):
    monkeypatch.setenv("T3CODE_HOME", _t3_home(tmp_path / "default", servers("default")))
    base = _t3_home(tmp_path / "other", servers("other"))
    main(["sweep", "--no-alert", "--json", "--base-dir", base])
    capsys.readouterr()
    assert json.loads((paths.state_dir() / "heartbeat.json").read_text())["environmentId"] == "other"


def test_the_default_port_is_used_without_a_runtime_record(tmp_path):
    script = probe_script(Host("local", None, "local", "zsh", t3_home=str(tmp_path)))
    start = script.index("port=")
    shell = script[start:script.index("printf '@@descriptor")] + "printf %s \"$port\""
    assert subprocess.run(["sh", "-c", shell], text=True, capture_output=True).stdout == "3773"


@pytest.fixture
def probe(tmp_path, monkeypatch):
    # Use synthetic policy files and a closed loopback port on either platform.
    host = Host("local", None, "local", "zsh", port=9, t3_home=str(tmp_path))
    (tmp_path / "userdata").mkdir()
    script = (probe_script(host)
              .replace("/Library/Managed Preferences/com.t3tools.t3code.plist", str(tmp_path / "profile.plist"))
              .replace("/Library/Application Support/T3Code/policy.json", str(tmp_path / "mac.json"))
              .replace("/etc/t3code/policy.json", str(tmp_path / "linux.json")))

    def read(platform="linux"):
        monkeypatch.setattr(doctor, "probe_script", lambda host: script.replace("sys.platform", repr(platform)))
        return collect(host)
    return read


def test_collect_reads_settings_without_a_server(tmp_path, probe):
    (tmp_path / "userdata" / "settings.json").write_text(json.dumps({
        "workflowsEnabled": True,
        "providerInstances": {"codex_main": {"apiKey": "never-read"}, "off": {"enabled": False}}}))
    out = probe()
    assert out["version"] is None and out["descriptor"] is None
    assert out["settings"] == {"workflowsEnabled": True, "providerInstances": ["codex_main"]}
    assert "never-read" not in json.dumps(out)
    assert evaluate(out, None).problems == ["descriptor-unreachable"]


def test_absent_settings_and_policy_use_defaults(probe):
    data = probe()
    data["descriptor"] = {"serverVersion": "0.1.16"}
    report = evaluate(data, None)
    assert report.workflows_enabled is False and report.linked_environments_enabled is True
    data["descriptor"] = D0113
    assert evaluate(data, None).linked_environments_enabled is False


@pytest.mark.parametrize("contents", [
    None, "{", "[]", '{"workflowsEnabled":"never-read","linkedEnvironmentsEnabled":1}'],
    ids=["unreadable", "malformed", "not-object", "not-boolean"])
def test_failed_settings_are_not_defaults(tmp_path, probe, contents):
    path = tmp_path / "userdata" / "settings.json"
    if contents is None:
        path.mkdir()
    else:
        path.write_text(contents)
    data = probe()
    assert "never-read" not in json.dumps(data)
    data["descriptor"] = D0113
    report = evaluate(data, None, ("workflows", "linked-environments"))
    assert report.problems == ["workflows-unknown", "linked-environments-unknown"]
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None).linked_environments_enabled is True


def test_one_invalid_flag_leaves_the_other_settings_readable(tmp_path, probe):
    (tmp_path / "userdata" / "settings.json").write_text(json.dumps({
        "workflowsEnabled": True, "linkedEnvironmentsEnabled": None, "providerInstances": {"one": {}}}))
    assert probe()["settings"] == {"workflowsEnabled": True, "linkedEnvironmentsEnabled": None,
                                   "providerInstances": ["one"]}


def test_output_of_a_failed_version_command_is_not_a_version(tmp_path, monkeypatch, probe):
    t3 = tmp_path / "t3"
    t3.write_text("#!/bin/sh\necho 't3 v0.1.16'\n")
    t3.chmod(0o755)
    monkeypatch.setenv("T3_BIN", str(t3))
    host = Host("local", None, "local", "zsh", port=9, t3_home=str(tmp_path))
    assert collect(host)["version"] == "t3 v0.1.16"
    t3.write_text("#!/bin/sh\necho 'error: need t3 >=0.1.16'\nexit 1\n")
    assert collect(host)["version"] is None


@pytest.mark.parametrize("platform, filename", [("linux", "linux.json"), ("darwin", "mac.json")])
def test_policy_file(tmp_path, probe, platform, filename):
    policy = tmp_path / filename
    policy.write_text(json.dumps(dict(DENY, settings={"other": "never-read"})))
    data = probe(platform)
    assert "never-read" not in json.dumps(data)
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None).linked_environments_enabled is False
    policy.write_text("{")
    data = probe(platform)
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None, ("linked-environments",)).problems == ["linked-environments-unknown"]
    assert evaluate(data, None).workflows_enabled is False


@pytest.mark.parametrize("contents", [None, '{"limits":[]}', '{"limits":{"linkedEnvironments":"never-read"}}'])
def test_unreadable_or_invalid_policy(tmp_path, probe, contents):
    policy = tmp_path / "linux.json"
    if contents is None:
        policy.mkdir()
    else:
        policy.write_text(contents)
    data = probe()
    assert "never-read" not in json.dumps(data)
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None).linked_environments_enabled is None


def test_mac_profile_precedes_policy_file(tmp_path, probe):
    (tmp_path / "mac.json").write_text("{}")
    profile = tmp_path / "profile.plist"
    profile.write_bytes(plistlib.dumps({"PayloadType": "never-read", "Forced": [
        {"mcx_preference_settings": LOCKED}]}))
    data = probe("darwin")
    assert "never-read" not in json.dumps(data)
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None).linked_environments_enabled is False
    profile.write_text("invalid")
    data = probe("darwin")
    data["descriptor"] = {"serverVersion": "0.1.16"}
    assert evaluate(data, None).linked_environments_enabled is None
