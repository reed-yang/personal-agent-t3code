import json
import os
import stat

import pytest

from personal_agent import t3cli
from personal_agent.t3cli import Client, T3CliError, run_json, run_text, t3_bin, thread_send


def fake_t3(directory, body):
    """A `t3` stand-in: a shell script that records its argv and stdin, then runs `body`."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "t3"
    path.write_text("#!/bin/sh\n"
                    f'printf "%s\\n" "$@" > "{directory}/argv"\n'
                    f'cat > "{directory}/stdin"\n'
                    + body + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def argv_of(directory):
    return (directory / "argv").read_text().splitlines()


def test_explicit_binary_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", "/opt/t3/bin/t3")
    assert t3_bin() == "/opt/t3/bin/t3"


def test_path_then_home_install(monkeypatch, tmp_path, isolated_env):
    monkeypatch.delenv("T3_BIN")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert t3_bin() == str(isolated_env / "home" / ".local" / "bin" / "t3")
    found = fake_t3(tmp_path / "bin", "true")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{tmp_path / 'empty'}")
    assert t3_bin() == str(found)


def test_missing_binary_is_a_cli_error():
    with pytest.raises(T3CliError, match="cannot run .*set T3_BIN"):
        run_text(["workflow", "list"])


def test_failed_command_is_never_an_empty_result(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, 'echo "server down" >&2; exit 3')))
    with pytest.raises(T3CliError) as e:
        run_json(["workflow", "list", "--json"])
    assert e.value.returncode == 3 and "server down" in str(e.value)


def test_errors_keep_both_streams_and_never_repeat_the_payload(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, "echo missing run; echo a warning >&2; exit 1")))
    with pytest.raises(T3CliError) as e:
        Client().signal({"choice": "A", "reason": "private words"}, run="r", wait="w", signal_id="i")
    assert "missing run" in str(e.value) and "a warning" in str(e.value)
    assert "private words" not in str(e.value)


def test_unparsable_output(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, "echo not-json")))
    with pytest.raises(T3CliError, match="unparsable output"):
        run_json(["workflow", "list", "--json"])


def test_base_dir_and_stdin_are_passed(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, """echo '{"messageId": "m1"}'""")))
    assert thread_send("thread-1", "hello\nworld", base_dir="/srv/t3") == {"messageId": "m1"}
    assert argv_of(tmp_path) == ["thread", "send", "thread-1", "-", "--json", "--base-dir", "/srv/t3"]
    assert (tmp_path / "stdin").read_text() == "hello\nworld"


def test_client_commands(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, """echo '{"thread": {"threadId": "t"}}'""")))
    cli = Client()
    assert cli.thread("t") == {"threadId": "t"}
    assert argv_of(tmp_path) == ["thread", "show", "t", "--messages", "0", "--json"]
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, "echo Delivered.")))
    assert cli.signal({"choice": "A"}, run="r", wait="w", signal_id="r:w:v1") == "Delivered."
    assert argv_of(tmp_path) == ["workflow", "signal", json.dumps({"choice": "A"}), "--run", "r",
                                 "--wait", "w", "--id", "r:w:v1"]


def test_timeout_is_a_cli_error(monkeypatch, tmp_path):
    monkeypatch.setenv("T3_BIN", str(fake_t3(tmp_path, "exec sleep 5")))
    with pytest.raises(T3CliError, match="timed out"):
        t3cli.run_text(["workflow", "list"], timeout=0.5)
