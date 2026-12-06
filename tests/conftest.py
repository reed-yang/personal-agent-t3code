import os
import shutil
from pathlib import Path

import pytest

from tests.gitutil import ENV, commit_file, git, make_repo

# Resolved before any test changes HOME, for the isolated-server tests only.
_REAL_T3 = (os.environ.get("T3_BIN") or shutil.which("t3")
            or str(Path.home() / ".local" / "bin" / "t3"))


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path_factory, request):
    """Every test gets its own HOME, config and state, and an isolated Git identity.

    Unit tests get a `t3` that does not exist, so nothing can reach a real T3 server;
    the iso tests keep the real binary and talk only to the server in PA_ISO_BASE_DIR.
    """
    root = tmp_path_factory.mktemp("env")
    for key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, ENV[key])
    monkeypatch.setenv("HOME", str(root / "home"))
    monkeypatch.setenv("PA_CONFIG_DIR", str(root / "config"))
    monkeypatch.setenv("PA_STATE_DIR", str(root / "state"))
    monkeypatch.delenv("T3CODE_HOME", raising=False)
    monkeypatch.delenv("PERSONAL_AGENT_SELF", raising=False)
    (root / "home").mkdir()
    if request.node.get_closest_marker("iso"):
        monkeypatch.setenv("T3_BIN", _REAL_T3)
    else:
        monkeypatch.setenv("T3_BIN", str(root / "no-t3-in-unit-tests"))
    return root


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path / "repo")


@pytest.fixture
def repo_with_origin(tmp_path):
    origin = tmp_path / "origin.git"
    origin.mkdir()
    git(origin, "init", "-q", "--bare", "-b", "main")
    r = make_repo(tmp_path / "work")
    git(r, "remote", "add", "origin", "git@example.com:example/project.git")
    git(r, "config", "remote.origin.pushurl", str(origin))
    git(r, "push", "-q", "origin", "main")
    commit_file(r, "local.txt", "not pushed\n")
    return r
