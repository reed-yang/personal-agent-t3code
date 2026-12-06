import json
import shlex

import pytest

from personal_agent.hostexec import run, ssh_argv
from personal_agent.hosts import LOCAL, Host, HostConfigError, get_host, load_hosts

ENV_ID = "00000000-0000-4000-8000-000000000001"


def test_local_host_runs_argv_directly():
    h = Host("local", None, "local", "zsh")
    assert ssh_argv(h, ["echo", "a b"]) == ["echo", "a b"]


def test_remote_host_quotes_through_login_shell():
    h = Host("home-mac", ENV_ID, "home-mac.example.com", "zsh")
    # ssh joins its remote arguments into one string that the remote shell
    # parses again, so the whole remote command is passed as one quoted word.
    assert ssh_argv(h, ["echo", "a b"]) == [
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
        "home-mac.example.com", "zsh -lc 'echo '\"'\"'a b'\"'\"''"]


def test_remote_command_survives_remote_reparse():
    h = Host("linux-box", None, "linux-box", "bash")
    remote = ssh_argv(h, ["sh", "-c", "printf '%s' \"x y\""])[-1]
    assert shlex.split(remote) == ["bash", "-lc", "sh -c 'printf '\"'\"'%s'\"'\"' \"x y\"'"]


def test_run_local_returns_stdout():
    assert run(Host("local", None, "local", "zsh"), ["printf", "ok"]).stdout == "ok"


def test_self_host_runs_locally(monkeypatch):
    monkeypatch.setenv("PERSONAL_AGENT_SELF", "home-mac")
    assert ssh_argv(Host("home-mac", ENV_ID, "home-mac", "zsh"), ["echo", "x"]) == ["echo", "x"]


def test_without_a_registry_only_the_local_host_exists():
    hosts = load_hosts()
    assert list(hosts) == [LOCAL]
    assert hosts[LOCAL] == Host("local", None, "local", "zsh", 3773, "~/.t3")
    with pytest.raises(HostConfigError, match="unknown host 'home-mac'"):
        get_host("home-mac")


def test_registry_in_the_config_dir(isolated_env):
    conf = isolated_env / "config"
    conf.mkdir()
    (conf / "hosts.json").write_text(json.dumps({
        "local": {"ssh": "local"},
        "home-mac": {"environmentId": ENV_ID, "ssh": "home-mac", "shell": "bash",
                        "port": 4000, "t3Home": "/srv/t3"}}))
    hub = get_host("home-mac")
    assert (hub.environment_id, hub.ssh, hub.shell, hub.port, hub.t3_home) == (
        ENV_ID, "home-mac", "bash", 4000, "/srv/t3")
    assert get_host("local").ssh == "local"


def test_explicit_registry_path(tmp_path):
    p = tmp_path / "hosts.json"
    p.write_text(json.dumps({"linux-box": {"ssh": "linux-box"}}))
    assert load_hosts(p)["linux-box"].shell == "zsh"
    with pytest.raises(HostConfigError, match="no host registry"):
        load_hosts(tmp_path / "missing.json")


@pytest.mark.parametrize("text", ['{"x": {"shell": "zsh"}}', "[1]", "{not json"])
def test_bad_registry_is_a_config_error(tmp_path, text):
    p = tmp_path / "hosts.json"
    p.write_text(text)
    with pytest.raises(HostConfigError):
        load_hosts(p)
