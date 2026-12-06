import json
import os

import pytest

from personal_agent.t3cli import T3CliError
from personal_agent.t3rpc import card_session


def runtime(base, **state):
    (base / "userdata").mkdir(parents=True, exist_ok=True)
    (base / "userdata" / "server-runtime.json").write_text(json.dumps(state))


def open_session(base):
    with card_session(str(base)):
        pass


def test_no_running_server(tmp_path):
    with pytest.raises(T3CliError, match="could not open a local T3 card session"):
        open_session(tmp_path)


def test_dead_server_pid(tmp_path):
    runtime(tmp_path, pid=2**22 + 12345, port=3773, origin="http://127.0.0.1:3773")
    with pytest.raises(T3CliError, match="could not open"):
        open_session(tmp_path)


def test_only_a_loopback_server_is_used(tmp_path):
    runtime(tmp_path, pid=os.getpid(), port=3773, origin="http://192.0.2.10:3773")
    with pytest.raises(T3CliError, match="could not open"):
        open_session(tmp_path)


def test_failed_credential_issue_reveals_nothing(tmp_path):
    # Loopback runtime, but no t3 binary to issue the session with.
    runtime(tmp_path, pid=os.getpid(), port=3773, origin="http://127.0.0.1:3773")
    with pytest.raises(T3CliError) as e:
        open_session(tmp_path)
    assert str(e.value).endswith("could not open a local T3 card session")
