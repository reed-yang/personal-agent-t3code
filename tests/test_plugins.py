import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from personal_agent import plugins
from personal_agent.__main__ import main
from tests.gitutil import commit_file, git, make_repo

ROOT = Path(__file__).resolve().parents[1]
SKILL = "---\nname: greet\ndescription: Say hello.\n---\nRun `pa hello`.\n"


def manifest(name="hello", extra=""):
    return (f'name = "{name}"\ndescription = "Say hello"\nrun = ["{sys.executable}", "{{plugin}}/main.py"]\n'
            f'skills = ["skills/greet"]\nneeds = ["nothing"]\n{extra}')


def program(word):
    return ("import json, os, sys\n"
            f"print(json.dumps(dict(word={word!r}, args=sys.argv[1:], cwd=os.getcwd(), env=dict(os.environ))))\n"
            "sys.exit(3)\n")


def write(folder: Path, name="hello", word="one", extra="") -> Path:
    (folder / "skills/greet").mkdir(parents=True, exist_ok=True)
    (folder / "skills/greet/SKILL.md").write_text(SKILL)
    (folder / "pa-plugin.toml").write_text(manifest(name, extra))
    (folder / "main.py").write_text(program(word))
    return folder


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "inbox"
    ws.mkdir()
    config = Path(os.environ["PA_CONFIG_DIR"])
    config.mkdir(parents=True, exist_ok=True)
    (config / "inbox.json").write_text(json.dumps({"workspaceRoot": str(ws)}))
    return ws


@pytest.fixture
def catalog(tmp_path):
    """A catalog with one plugin; the profile points at it."""
    repo = make_repo(tmp_path / "catalog")
    write(repo / "hello")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "hello")
    config = Path(os.environ["PA_CONFIG_DIR"])
    config.mkdir(parents=True, exist_ok=True)
    (config / "profile.toml").write_text(f'[plugins]\ncatalog = "{repo}"\n')
    return repo


@pytest.fixture
def pa(capsys):
    def call(*argv, ok=True):
        code = main(["plugin", *map(str, argv)])
        out = json.loads(capsys.readouterr().out)
        assert code == int(not ok) and ("error" in out) == (not ok), out
        return out
    return call


def hello(*argv, cwd=None, **env):
    """`pa hello` as the user runs it: a real process, because it replaces itself."""
    p = subprocess.run([sys.executable, "-m", "personal_agent", "hello", *argv], capture_output=True, text=True,
                       cwd=cwd, env={**os.environ, "PYTHONPATH": str(ROOT), **env})
    return p.returncode, json.loads(p.stdout) if p.stdout else p.stderr


def links(ws):
    return [ws / base / "greet" for base in plugins.SKILL_DIRS]


def test_catalog_install_run_and_remove(pa, catalog, workspace, tmp_path):
    [entry] = pa("list", "--available")["available"]
    assert entry["name"] == "hello" and entry["needs"] == ["nothing"] and not entry["installed"]

    assert pa("add", "hello", "--dry-run")["installed"] is False
    assert pa("list") == {"installed": []} and not (workspace / ".claude").exists()

    added = pa("add", "hello")
    assert added["commit"] == git(catalog, "rev-parse", "HEAD") and added["command"] == "pa hello"
    assert all((link / "SKILL.md").read_text() == SKILL for link in links(workspace))
    assert pa("list", "--available")["available"][0]["installed"]

    code, ran = hello("--flag", "a b", cwd=tmp_path, VIRTUAL_ENV="/venv")
    assert code == 3 and ran["args"] == ["--flag", "a b"] and ran["cwd"] == str(tmp_path.resolve())
    assert not {"PYTHONPATH", "VIRTUAL_ENV"} & ran["env"].keys()
    data = Path(ran["env"]["PA_PLUGIN_DATA"])
    (data / "kept.txt").write_text("x")

    assert "already installed" in pa("add", "hello", ok=False)["error"]
    assert pa("remove", "hello")["kept"] == [str(data)]
    assert pa("list") == {"installed": []} and (data / "kept.txt").exists()
    assert not any(os.path.lexists(link) for link in links(workspace))
    assert list(plugins._root().iterdir()) == []


def test_update_waits_for_the_reviewed_commit(pa, catalog, workspace):
    old = pa("add", "hello")["commit"]
    commit_file(catalog, "other/file.txt", "another plugin\n")
    assert pa("update", "hello")["state"] == "current"

    commit_file(catalog, "hello/main.py", program("two"))
    new = git(catalog, "rev-parse", "HEAD")
    offer = pa("update", "hello")
    assert (offer["from"], offer["to"], offer["files"]) == (old, new, ["M\thello/main.py"])
    diff = subprocess.run(offer["review"], shell=True, capture_output=True, text=True, check=True).stdout
    assert "'two'" in diff and "another plugin" not in diff
    assert hello()[1]["word"] == "one"

    assert "full commit" in pa("update", "hello", "--reviewed", new[:12], ok=False)["error"]
    pa("update", "hello", "--reviewed", "0" * 40, ok=False)
    assert hello()[1]["word"] == "one"
    pa("update", "hello", "--reviewed", new)
    assert hello()[1]["word"] == "two" and pa("list")["installed"][0]["commit"] == new
    assert all(new in str(link.resolve()) for link in links(workspace))

    commit_file(catalog, "hello/main.py", program("three"))
    pa("update", "hello", "--reviewed", pa("update", "hello")["to"])
    assert not (plugins._root() / "hello/code" / old).exists()
    pa("update", "hello", "--reviewed", old)  # going back
    assert hello()[1]["word"] == "one"


def test_an_update_that_no_longer_fits_changes_nothing(pa, catalog, workspace):
    pa("add", "hello")
    commit_file(catalog, "hello/pa-plugin.toml", manifest(extra='jobs = ["x"]\n'))
    assert "newer pa" in pa("update", "hello", ok=False)["error"]
    assert "newer pa" in pa("update", "hello", "--reviewed", git(catalog, "rev-parse", "HEAD"), ok=False)["error"]
    assert hello()[1]["word"] == "one" and all(link.exists() for link in links(workspace))
    assert "newer pa" in pa("list", "--available")["available"][0]["error"]


def test_fork_is_the_users_own_copy(pa, catalog, workspace, tmp_path):
    commit = pa("add", "hello")["commit"]
    mine = tmp_path / "mine/hello"
    assert pa("fork", "hello", mine)["folder"] == str(mine.resolve())
    assert commit in git(mine, "log", "-1", "--format=%s") and git(mine, "status", "--porcelain") == ""
    (mine / "main.py").write_text(program("mine"))
    assert hello()[1]["word"] == "mine"
    assert all(link.resolve() == (mine / "skills/greet").resolve() for link in links(workspace))
    assert "change it there" in pa("update", "hello", ok=False)["error"]
    assert str(mine.resolve()) in pa("remove", "hello")["kept"] and (mine / "main.py").exists()


def test_git_url_with_path_and_ref(pa, catalog):
    git(catalog, "tag", "v1")
    commit_file(catalog, "hello/main.py", program("two"))
    added = pa("add", f"file://{catalog}", "--path", "hello", "--ref", "v1")
    assert added["commit"] == git(catalog, "rev-parse", "v1") and hello()[1]["word"] == "one"
    assert pa("update", "hello")["state"] == "current"


def test_a_folder_runs_in_place_and_a_broken_one_harms_nothing_else(pa, workspace, tmp_path, capsys, monkeypatch):
    folder = write(tmp_path / "own")
    monkeypatch.chdir(tmp_path)
    pa("add", "./own")
    write(folder, word="edited")
    assert hello()[1]["word"] == "edited"

    with pytest.raises(SystemExit):
        main(["--help"])
    assert "Plugins: hello" in capsys.readouterr().out
    (folder / "main.py").unlink()
    (folder / "pa-plugin.toml").write_text("not toml")
    assert "pa-plugin.toml" in pa("list")["installed"][0]["error"]
    code, err = hello()
    assert code == 1 and err.startswith("pa hello: pa-plugin.toml")
    assert "hello" in plugins.relink(workspace)[0]
    pa("remove", "hello")


@pytest.mark.parametrize("extra, name, error", [
    ('checks = ["x"]\n', "hello", "newer pa"),
    ("", "sweep", "core command"),
    ("", "../hello", "short lowercase name"),
])
def test_refused_manifests(pa, workspace, tmp_path, extra, name, error):
    assert error in pa("add", write(tmp_path / "own", name, extra=extra), ok=False)["error"]
    assert pa("list") == {"installed": []}


def test_skill_outside_the_plugin_is_refused(pa, workspace, tmp_path):
    folder = write(tmp_path / "own")
    (folder / "pa-plugin.toml").write_text('name = "hello"\ndescription = "x"\nskills = ["../other"]\n')
    write(tmp_path / "other")
    assert "no SKILL.md" in pa("add", folder, ok=False)["error"]


def test_the_users_own_skill_is_not_replaced(pa, workspace, tmp_path):
    own = links(workspace)[1]
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("mine")
    assert "already exists" in pa("add", write(tmp_path / "own"), ok=False)["error"]
    assert (own / "SKILL.md").read_text() == "mine" and not links(workspace)[0].exists()


def test_unknown_sources(pa, catalog):
    for source in ("nothing", "ext::sh -c true", "http://example.com/x.git", "Bad Name"):
        pa("add", source, ok=False)
    pa("update", "nothing", ok=False)
    pa("remove", "../hello", ok=False)


def test_relink_after_the_workspace_is_created(pa, tmp_path):
    pa("add", write(tmp_path / "own"))
    ws = tmp_path / "later"
    ws.mkdir()
    assert plugins.relink(ws) == [] and plugins.relink(ws) == []
    assert all((link / "SKILL.md").exists() for link in links(ws))
    pa("remove", "hello")
    assert not any(os.path.lexists(link) for link in links(ws))
