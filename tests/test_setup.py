import argparse
import json
import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from personal_agent import plugins, profile, setup
from personal_agent.registry import COMMANDS
from tests.gitutil import git

ROOT = Path(__file__).resolve().parents[1]

FAKE_T3 = r'''#!{python}
"""A fake `t3`: records its arguments and answers like T3 nightly 0.1.14."""
import json, os, sys
from pathlib import Path

path = Path(os.environ["FAKE_T3_STATE"])
state = json.loads(path.read_text()) if path.exists() else {"projects": [], "threads": [], "calls": []}
argv = sys.argv[1:]
state["calls"].append(argv)
path.write_text(json.dumps(state))
args = list(argv)
if "--base-dir" in args:
    i = args.index("--base-dir")
    del args[i:i + 2]
cmd = args[:2]
if cmd == ["project", "add"]:
    root = args[2]
    if root in state["projects"]:
        print(f"An active project already exists for '{root}'.", file=sys.stderr)
        sys.exit(1)
    state["projects"].append(root)
    path.write_text(json.dumps(state))
    print(f"Added project 00000000-0000-4000-8000-0000000000a{len(state['projects'])} (x) at {root}.")
elif cmd == ["thread", "start"]:
    tid = f"00000000-0000-4000-8000-00000000000{len(state['threads']) + 1}"
    state["threads"].append(tid)
    path.write_text(json.dumps(state))
    print(json.dumps({"threadId": tid, "projectId": "00000000-0000-4000-8000-0000000000aa",
                      "runId": "00000000-0000-4000-8000-0000000000bb"}))
elif cmd == ["thread", "show"]:
    if os.environ.get("FAKE_SHOW_ERROR"):
        print(os.environ["FAKE_SHOW_ERROR"], file=sys.stderr)
        sys.exit(1)
    if args[-1] not in state["threads"]:
        print("The thread was not found.", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"thread": {"threadId": args[-1]}, "messages": [], "error": None}))
else:
    print(f"unexpected: {argv}", file=sys.stderr)
    sys.exit(2)
'''

FAKE_LAUNCHCTL = r'''#!{python}
"""A fake `launchctl`: records its arguments and tracks loaded labels."""
import json, os, sys
from pathlib import Path

path = Path(os.environ["FAKE_LAUNCHCTL_STATE"])
state = json.loads(path.read_text()) if path.exists() else {"loaded": [], "calls": []}
argv = sys.argv[1:]
state["calls"].append(argv)
code = 0
if argv[0] == "bootstrap":
    state["loaded"].append(Path(argv[2]).name[:-len(".plist")])
elif argv[0] in ("bootout", "print"):
    label = argv[1].rsplit("/", 1)[1]
    code = 0 if label in state["loaded"] else 113
    if argv[0] == "bootout" and code == 0:
        state["loaded"].remove(label)
path.write_text(json.dumps(state))
sys.exit(code)
'''


class Env:
    def __init__(self, root: Path):
        self.root = root
        self.ws = root / "work space" / "inbox"
        self.cards_ws = root / "work space" / "cards"
        self.config = Path(os.environ["PA_CONFIG_DIR"])
        self.state = Path(os.environ["PA_STATE_DIR"])
        self.t3_state = root / "fake-t3.json"
        self.launchctl_state = root / "fake-launchctl.json"
        self.t3_home = root / "t3home"
        self.bin = root / "bin"

    def write_profile(self, extra: str = "", path: Path | None = None) -> Path:
        path = path or self.config / "profile.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'[workspace]\ninbox = "{self.ws}"\n[t3]\nbase_dir = "{self.t3_home}"\n'
                        + extra)
        return path

    def t3_calls(self) -> list[list[str]]:
        if not self.t3_state.exists():
            return []
        return json.loads(self.t3_state.read_text())["calls"]

    def launchctl_calls(self) -> list[list[str]]:
        if not self.launchctl_state.exists():
            return []
        return json.loads(self.launchctl_state.read_text())["calls"]

    def commits(self, ws: Path | None = None) -> list[str]:
        return git(ws or self.ws, "log", "--format=%s").splitlines()


def _script(path: Path, text: str) -> Path:
    path.write_text(text.replace("{python}", sys.executable))
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env(tmp_path)
    e.bin.mkdir()
    _script(e.bin / "t3", FAKE_T3)
    _script(e.bin / "pa", "#!/bin/sh\nexit 0\n")
    launchctl = _script(e.bin / "launchctl", FAKE_LAUNCHCTL)
    (e.t3_home / "userdata").mkdir(parents=True)
    (e.t3_home / "userdata" / "environment-id").write_text("00000000-0000-4000-8000-0000000000ee\n")
    monkeypatch.setenv("T3_BIN", str(e.bin / "t3"))
    monkeypatch.setenv("FAKE_T3_STATE", str(e.t3_state))
    monkeypatch.setenv("FAKE_LAUNCHCTL_STATE", str(e.launchctl_state))
    monkeypatch.setenv("PATH", f"{e.bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(setup, "LAUNCHCTL", str(launchctl))
    monkeypatch.setattr(setup, "IS_MACOS", True)
    return e


def init(*argv: str) -> int:
    parser = argparse.ArgumentParser(prog="pa")
    sub = parser.add_subparsers(dest="cmd", required=True)
    COMMANDS["init"](sub.add_parser("init"))
    args = parser.parse_args(["init", *argv])
    return args.func(args)


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(root).parts}


# --- template engine -----------------------------------------------------------

def test_render_substitutes_and_resolves_nested_blocks():
    ctx = {"a": {"b": "x"}, "on": True, "off": False}
    text = ("{{ a.b }}\n<!-- if on -->\nshown {{a.b}}\n<!-- if off -->\nhidden\n<!-- end -->\n"
            "<!-- end -->\n<!-- if not off -->inline<!-- end -->|<!-- if off -->no<!-- end -->\n")
    assert setup.render(text, ctx) == "x\nshown x\ninline|\n"


@pytest.mark.parametrize("text, message", [
    ("{{missing}}", "unknown template key"),
    ("<!-- if missing -->x<!-- end -->", "unknown template key"),
    ("<!-- if on -->x", "without <!-- end -->"),
    ("x<!-- end -->", "without <!-- if -->"),
    ("{{a}}", "not a scalar"),
])
def test_render_errors(text, message):
    with pytest.raises(setup.TemplateError, match=message):
        setup.render(text, {"on": True, "a": {"b": 1}})


def test_render_escapes_values_only():
    assert setup.render("<s>{{v}}</s>", {"v": "a&b<c"}, escape=lambda s: s.replace("&", "&amp;")
                        .replace("<", "&lt;")) == "<s>a&amp;b&lt;c</s>"


def test_rules_render_every_module_and_autonomy_level_cleanly():
    leftovers = re.compile(r"\{\{\s*[\w.]+\s*\}\}|<!-- (if|end)")
    for level in ("ask", "trusted"):
        for modules in ("cards = false\nsweep = false\nbrief = false",
                        "cards = true\nsweep = true\nbrief = true"):
            prof = profile.parse(f'[autonomy]\nlevel = "{level}"\nnotes = ["Be brief."]\n'
                                 f"[modules]\n{modules}\n")
            ctx = setup.context(prof)
            for text in (setup.inbox_rules(ctx), setup.cards_rules(ctx), setup.welcome_message(ctx)):
                assert not leftovers.search(text)
                assert "\n\n\n" not in text
            rules = setup.inbox_rules(ctx)
            assert ("PA-HEALTH v1" in rules) == ("sweep = true" in modules)
            assert ("PA-CARD-RESULT v1" in rules) == ("cards = true" in modules)
            assert ("## The daily brief" in rules) == ("brief = true" in modules)
            assert ("Ask the\nowner first" in rules) == (level == "ask")
            assert "- Be brief." in rules
            assert "pa improve record" in rules and "pa improve status" in rules


# --- pa init -------------------------------------------------------------------

def test_first_run_creates_the_profile_and_stops_for_review(env, capsys):
    assert init() == 0
    assert (env.config / "profile.toml").read_text() == profile.example_text()
    assert "Review" in capsys.readouterr().out
    assert not env.ws.exists() and env.t3_calls() == []


def test_dry_run_changes_nothing(env, capsys):
    env.write_profile("[modules]\nsweep = true\ncards = true\n")
    before = snapshot(env.root)
    assert init("--dry-run") == 0
    out = capsys.readouterr().out
    assert snapshot(env.root) == before
    assert env.t3_calls() == [] and env.launchctl_calls() == []
    assert not env.ws.exists()
    for expected in ("would run git init", "would create", "would run t3 project add",
                     "would run t3 thread start", "inbox.json", "cards.json",
                     "local.personal-agent.sweep", "local.personal-agent.cards"):
        assert expected in out, expected


def test_dry_run_without_profile_creates_nothing(env, capsys):
    assert init("--dry-run") == 0
    assert "Would stop here" in capsys.readouterr().out
    assert not (env.config / "profile.toml").exists()


def test_init_sets_up_workspace_project_and_thread(env, capsys):
    env.write_profile('[agent]\nname = "Ada"\nreply_max_lines = 6\n')
    assert init() == 0
    ws = env.ws
    rules = (ws / "CLAUDE.md").read_text()
    assert rules.startswith("<!-- Generated by `pa init`") and "# Ada\n" in rules
    assert "At most 6 lines" in rules and "@MEMORY.md" in rules
    assert '"providerInstanceId": "codex"' in rules and '"reasoningEffort": "high"' in rules
    settings = json.loads((ws / ".claude" / "settings.json").read_text())
    assert settings["language"] == "English" and settings["autoMemoryEnabled"] is False
    assert settings["bashOutputMaxChars"] == 5000
    stop = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert len(stop) == 1 and "memory-snapshot.sh" in stop[0]  # English: no reply guard
    for hook in setup.HOOKS:
        assert os.access(ws / ".claude" / "hooks" / hook, os.X_OK)
    memory = (ws / "MEMORY.md").read_text()
    assert memory == (ROOT / "examples" / "memory" / "MEMORY.md").read_text()
    assert re.findall(r"^## .*", memory, re.M) == ["## About you", "## Standing instructions",
                                                 "## Topic index"]
    assert list((ws / "private").iterdir()) == [ws / "private/tasks.md"]
    assert (ws / "private/tasks.md").read_text().strip() == "## Open tasks"
    assert "private/tasks.md" in rules and "@private/" not in rules and "## Open tasks" not in rules
    assert "private/" in rules.split("## Worker\n")[1]
    assert (ws / "knowledge" / "README.md").exists()
    assert git(ws, "config", "--local", "user.email") == "pa@localhost"
    assert env.commits() == ["pa init: rules, settings and hooks"]
    assert git(ws, "status", "--porcelain") == ""

    calls = env.t3_calls()
    base = ["--base-dir", str(env.t3_home)]
    assert calls[0] == ["project", "add", *base, str(ws)]
    start = calls[1]
    assert start[:2] == ["thread", "start"] and start[2:4] == base
    assert start[4:-2] == ["--json", "--title", "Ada Inbox", "--provider", "claudeAgent",
                           "--model", "claude-opus-5-5", "--option", "effort=high"]
    assert start[-2] == str(ws)
    assert start[-1].startswith("PA-SETUP v1") and "at most 6 lines, in English" in start[-1]
    assert len(calls) == 2
    inbox = json.loads((env.config / "inbox.json").read_text())
    assert inbox == {"projectId": "00000000-0000-4000-8000-0000000000aa",
                     "threadId": "00000000-0000-4000-8000-000000000001", "workspaceRoot": str(ws)}
    out = capsys.readouterr().out
    assert 'pin "Ada Inbox"' in out
    assert not (Path.home() / "Library" / "LaunchAgents").exists()


def test_second_run_is_idempotent(env):
    env.write_profile()
    assert init() == 0
    before = snapshot(env.ws)
    commits = env.commits()
    assert init() == 0
    assert snapshot(env.ws) == before and env.commits() == commits
    calls = env.t3_calls()
    # project add again (refused as already registered), then only a check of the thread.
    assert [c[:2] for c in calls] == [["project", "add"], ["thread", "start"],
                                      ["project", "add"], ["thread", "show"]]
    assert calls[-1][-1] == "00000000-0000-4000-8000-000000000001"


def test_memory_is_never_overwritten(env):
    env.write_profile()
    env.ws.mkdir(parents=True)
    (env.ws / "MEMORY.md").write_text("# Memory\n\n## About you\n- Likes tea (said 2026-01-02).\n")
    (env.ws / "knowledge").mkdir()
    (env.ws / "knowledge" / "README.md").write_text("my own notes\n")
    (env.ws / "knowledge" / "garden.md").write_text("- Water on Fridays.\n")
    mem = snapshot(env.ws)
    assert init() == 0
    assert init("--update") == 0
    after = snapshot(env.ws)
    for name in ("MEMORY.md", "knowledge/README.md", "knowledge/garden.md"):
        assert after[name] == mem[name]
    assert git(env.ws, "show", "HEAD:MEMORY.md") == mem["MEMORY.md"].decode().strip()


@pytest.mark.parametrize("args", [(), ("--update",)])
@pytest.mark.parametrize("suffix", [b"## Topic index\n- Custom index", b""], ids=["index", "eof"])
def test_upgrade_moves_only_open_tasks_once(env, args, suffix):
    env.write_profile()
    env.ws.mkdir(parents=True)
    memory = env.ws / "MEMORY.md"
    tasks = env.ws / "private/tasks.md"
    before = b"# Memory\r\n\r\n## About you\r\n- Tea.  \r\n\r\n## Custom\n```\nMy notes\n```\n"
    section = "## Open tasks\r\n\r\n#42 Compare cafés.  \r\n### Later\n- Check prices.".encode()
    if suffix:
        section += b"\n\n"
    original = before + section + suffix
    git(env.ws, "init", "-q")
    memory.write_text("## Open tasks\n")
    git(env.ws, "add", "MEMORY.md")
    git(env.ws, "commit", "-q", "-m", "Initial memory")
    memory.write_bytes(original)
    previous = git(env.ws, "hash-object", "MEMORY.md")
    assert init(*args) == 0
    assert tasks.read_bytes() == section
    assert memory.read_bytes() == before + suffix
    assert git(env.ws, "rev-parse", "HEAD~1:MEMORY.md") == previous
    assert git(env.ws, "status", "--porcelain") == ""
    files, commits = snapshot(env.ws), env.commits()
    assert init(*args) == 0
    assert snapshot(env.ws) == files and env.commits() == commits


def test_upgrade_keeps_edits_when_both_files_exist(env, capsys):
    env.write_profile()
    assert init() == 0
    memory = env.ws / "MEMORY.md"
    tasks = env.ws / "private/tasks.md"
    tasks.write_text("- Check prices.\n")
    memory.write_text("## Open tasks\n- Compare shops.\n")
    files, commits = snapshot(env.ws), env.commits()
    capsys.readouterr()
    for args in (("--update",), ()):
        assert init(*args) == 0
        out = capsys.readouterr().out
        assert "Open tasks" in out and "private/tasks.md" in out and "both" in out
        assert snapshot(env.ws) == files and env.commits() == commits
    memory.write_text("## About you\n")
    assert init() == 0
    assert tasks.read_text() == "- Check prices.\n"


@pytest.mark.parametrize("text", ["## Open tasks\n- A\n## Open tasks\n- B\n",
                                  "## Open tasks (edited)\n- A\n",
                                  "```md\n## Open tasks\n- Example\n```\n",
                                  "````md\n```\n## Open tasks\n- Example\n## Topic index\n```\n````\n",
                                  "<!--\n## Open tasks\n- Example\n-->\n",
                                  "## Open tasks\n- A\n\nTopic index\n-----------\n- Keep\n"])
def test_upgrade_leaves_ambiguous_sections_alone(env, capsys, text):
    env.write_profile()
    env.ws.mkdir(parents=True)
    memory = env.ws / "MEMORY.md"
    memory.write_text(text)
    assert init() == 0
    assert "ambiguous Open tasks" in capsys.readouterr().out
    assert memory.read_text() == text and not (env.ws / "private/tasks.md").exists()


@pytest.mark.parametrize("private", ["ignored", "link"])
def test_upgrade_keeps_tasks_that_git_cannot_track_in_place(env, capsys, private):
    env.write_profile()
    env.ws.mkdir(parents=True)
    memory = env.ws / "MEMORY.md"
    memory.write_text("## Open tasks\n- Check prices.\n")
    outside = env.root / "outside"
    outside.mkdir()
    if private == "link":
        (env.ws / "private").symlink_to(outside)
    else:
        (env.ws / ".gitignore").write_text("private/\n")
    for _ in range(2):
        assert init("--update") == 0
        assert "cannot track private/tasks.md" in capsys.readouterr().out
        assert memory.read_text() == "## Open tasks\n- Check prices.\n"
        assert not (env.ws / "private/tasks.md").exists() and not list(outside.iterdir())


def test_upgrade_dry_run_only_describes_the_move(env, capsys):
    env.write_profile()
    env.ws.mkdir(parents=True)
    (env.ws / "MEMORY.md").write_text("## Open tasks\n- Check prices.\n")
    for args in ((), ("--update",)):
        assert init("--dry-run", *args) == 0
        out = capsys.readouterr().out
        assert "would move" in out and "private/tasks.md" in out and "Check prices" not in out
        assert list(env.ws.iterdir()) == [env.ws / "MEMORY.md"]
    assert env.t3_calls() == []


def test_upgrade_rechecks_memory_after_writing_tasks(env, monkeypatch, capsys):
    env.write_profile()
    env.ws.mkdir(parents=True)
    memory = env.ws / "MEMORY.md"
    tasks = env.ws / "private/tasks.md"
    section = b"## Open tasks\n- Compare shops.\n"
    memory.write_bytes(section)
    edited = section + b"- Check prices.\n"
    original_open = Path.open

    def edit_before_read(path, mode="r", *args, **kwargs):
        if path == memory and "r" in mode and tasks.exists():
            monkeypatch.setattr(Path, "open", original_open)
            memory.write_bytes(edited)
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", edit_before_read)
    assert init("--update") == 0
    assert tasks.read_bytes() == section
    assert memory.read_bytes() == edited
    assert "MEMORY.md changed" in capsys.readouterr().out


def test_upgrade_does_not_replace_a_task_file_created_during_the_move(env, monkeypatch, capsys):
    env.write_profile()
    env.ws.mkdir(parents=True)
    memory = env.ws / "MEMORY.md"
    tasks = env.ws / "private/tasks.md"
    memory.write_text("## Open tasks\n- Compare shops.\n")
    commit = setup._commit

    def create_tasks(ws, paths, message):
        result = commit(ws, paths, message)
        if paths == ["MEMORY.md"]:
            tasks.parent.mkdir()
            tasks.write_text("- Check prices.\n")
        return result

    monkeypatch.setattr(setup, "_commit", create_tasks)
    assert init("--update") == 0
    assert tasks.read_text() == "- Check prices.\n"
    assert memory.read_text() == "## Open tasks\n- Compare shops.\n"
    assert "kept both" in capsys.readouterr().out


@pytest.mark.parametrize("missing", [
    "The thread was not found.",
    "Thread 00000000-0000-4000-8000-000000000999 is no longer available. Thread ids belong to one environment.",
])
def test_missing_thread_is_replaced(env, monkeypatch, missing):
    env.write_profile()
    monkeypatch.setenv("FAKE_SHOW_ERROR", missing)
    env.config.mkdir(parents=True, exist_ok=True)
    (env.config / "inbox.json").write_text(json.dumps({
        "projectId": "p", "threadId": "00000000-0000-4000-8000-000000000999",
        "workspaceRoot": str(env.ws)}))
    assert init() == 0
    calls = env.t3_calls()
    assert [c[:2] for c in calls] == [["project", "add"], ["thread", "show"], ["thread", "start"]]
    assert json.loads((env.config / "inbox.json").read_text())["threadId"] \
        == "00000000-0000-4000-8000-000000000001"


def test_failed_thread_lookup_does_not_replace_the_inbox(env, monkeypatch, capsys):
    env.write_profile()
    assert init() == 0
    record = env.config / "inbox.json"
    before = record.read_bytes()
    monkeypatch.setenv("FAKE_SHOW_ERROR", "Could not read server state")
    assert init() == 1
    assert "Could not read server state" in capsys.readouterr().err
    assert record.read_bytes() == before
    assert len([c for c in env.t3_calls() if c[:2] == ["thread", "start"]]) == 1


def test_plugin_skills_are_linked_and_a_broken_plugin_does_not_stop_init(env, tmp_path, capsys):
    env.write_profile()
    for name in ("good", "gone"):
        (tmp_path / name / "skill").mkdir(parents=True)
        (tmp_path / name / "skill/SKILL.md").write_text("---\nname: skill\n---\n")
        (tmp_path / name / "pa-plugin.toml").write_text(f'name = "{name}"\ndescription = "x"\nskills = ["skill"]\n')
        plugins.add(str(tmp_path / name))
    (tmp_path / "gone/pa-plugin.toml").unlink()
    assert init() == 0
    assert "plugin gone: no pa-plugin.toml" in capsys.readouterr().out
    assert (env.ws / ".claude/skills/skill/SKILL.md").exists() and (env.ws / ".agents/skills/skill/SKILL.md").exists()


@pytest.mark.parametrize("front, full, worker_only", [
    ("claudeAgent", "CLAUDE.md", "AGENTS.md"), ("codex_work", "AGENTS.md", "CLAUDE.md"),
    ("cursor", "CLAUDE.md", None), ("", "CLAUDE.md", None)])
def test_only_the_front_models_file_holds_its_rules(env, front, full, worker_only):
    model = "m" if front else ""
    env.write_profile(f'[agent]\nname = "Ada"\n[models.front]\nprovider = "{front}"\nmodel = "{model}"\n')
    assert init("--no-thread") == 0
    rules = (env.ws / full).read_text()
    assert "# Ada\n" in rules and "## Answer or dispatch" in rules
    if worker_only is None:
        assert (env.ws / "AGENTS.md").read_text() == rules
        return
    other = (env.ws / worker_only).read_text()
    assert f"read the `{full}` next to" in other and "## Answer or dispatch" not in other
    assert other.split("## Worker\n")[1] == rules.split("## Worker\n")[1]


def test_no_thread_starts_nothing(env, capsys):
    env.write_profile()
    assert init("--no-thread") == 0
    assert [c[:2] for c in env.t3_calls()] == [["project", "add"]]
    assert not (env.config / "inbox.json").exists()
    assert "without --no-thread" in capsys.readouterr().out


def test_explicit_profile_path(env):
    path = env.write_profile('[agent]\nname = "Bo"\n', path=env.root / "elsewhere.toml")
    assert init("--profile", str(path)) == 0
    assert "# Bo\n" in (env.ws / "CLAUDE.md").read_text()
    assert not (env.config / "profile.toml").exists()


def test_update_rerenders_rules_settings_and_hooks_only(env):
    path = env.write_profile()
    assert init() == 0
    calls = len(env.t3_calls())
    path.write_text(path.read_text() + '[agent]\nlanguage = "Simplified Chinese"\n'
                    'reply_max_lines = 5\n[modules]\nsweep = true\n')
    assert init("--update") == 0
    assert len(env.t3_calls()) == calls and env.launchctl_calls() == []
    rules = (env.ws / "CLAUDE.md").read_text()
    assert "in Simplified Chinese" in rules and "At most 5 lines" in rules
    assert "PA-HEALTH v1" in rules
    settings = json.loads((env.ws / ".claude" / "settings.json").read_text())
    assert settings["language"] == "Simplified Chinese"
    stop = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert any("reply-guard.py" in c for c in stop)
    assert "Simplified Chinese" in (env.ws / ".claude" / "hooks" / "post-compact.sh").read_text()
    assert env.commits()[0] == "pa init --update: rules, settings and hooks"
    assert git(env.ws, "status", "--porcelain") == ""


def test_update_needs_an_existing_setup(env, capsys):
    assert init("--update") == 1
    assert "no profile" in capsys.readouterr().err
    env.write_profile()
    assert init("--update") == 1
    assert "no workspace" in capsys.readouterr().err


def test_local_edits_to_rules_stay_in_history(env):
    env.write_profile()
    assert init() == 0
    (env.ws / "AGENTS.md").write_text("my hand-written rules\n")
    assert init("--update") == 0
    assert (env.ws / "AGENTS.md").read_text().startswith("<!-- Generated")
    assert env.commits()[:2] == ["pa init --update: rules, settings and hooks",
                                 "Keep local edits before pa init re-renders them"]
    assert git(env.ws, "show", "HEAD~1:AGENTS.md") == "my hand-written rules"


def test_settings_keep_the_owners_keys_and_hooks(env):
    env.write_profile('[agent]\nlanguage = "Korean"\n')
    settings_path = env.ws / ".claude" / "settings.json"
    same_name = {"type": "command", "command": 'python3 "$HOME/.claude/hooks/memory-cap.py"'}
    settings_path.parent.mkdir(parents=True)
    user_hook = {"type": "command", "command": "echo mine"}
    settings_path.write_text(json.dumps({
        "permissions": {"deny": ["WebFetch"]}, "language": "French",
        "hooks": {"Stop": [{"hooks": [user_hook]}],
                  "PreToolUse": [{"matcher": "Bash", "hooks": [user_hook, same_name]}]}}))
    assert init() == 0
    assert init("--update") == 0
    settings = json.loads(settings_path.read_text())
    assert settings["permissions"] == {"deny": ["WebFetch"]}
    assert settings["language"] == "Korean"
    assert settings["hooks"]["PreToolUse"] == [{"matcher": "Bash", "hooks": [user_hook, same_name]}]
    stop = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert stop.count("echo mine") == 1
    assert sum("reply-guard.py" in c for c in stop) == 1
    assert sum("memory-snapshot.sh" in c for c in stop) == 1
    assert len(settings["hooks"]["SessionStart"]) == 1


def test_invalid_settings_stop_the_run(env, capsys):
    env.write_profile()
    settings_path = env.ws / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("{not json")
    assert init() == 1
    assert "not valid JSON" in capsys.readouterr().err
    assert settings_path.read_text() == "{not json"


def test_project_add_failure_is_reported(env, capsys, monkeypatch):
    env.write_profile()
    monkeypatch.setenv("T3_BIN", str(env.root / "missing-t3"))
    assert init() == 1
    assert "cannot run" in capsys.readouterr().err


def test_modules_render_and_load_launch_agents(env, capsys):
    env.write_profile('[modules]\nsweep = true\ncards = true\n[services]\nlabel_prefix = "org.example.pa"\n')
    assert init() == 0
    agents = Path.home() / "Library" / "LaunchAgents"
    sweep = plistlib.loads((agents / "org.example.pa.sweep.plist").read_bytes())
    cards = plistlib.loads((agents / "org.example.pa.cards.plist").read_bytes())
    assert sweep["Label"] == "org.example.pa.sweep"
    assert sweep["ProgramArguments"] == [str(env.bin / "pa"), "sweep"]
    assert cards["ProgramArguments"] == [str(env.bin / "pa"), "relay", "cards", "--quiet-idle"]
    assert sweep["StartInterval"] == 300 and cards["StartInterval"] == 30
    envvars = sweep["EnvironmentVariables"]
    assert envvars["HOME"] == str(Path.home())
    assert envvars["PA_CONFIG_DIR"] == str(env.config) and envvars["PA_STATE_DIR"] == str(env.state)
    assert envvars["T3_BIN"] == str(env.bin / "t3") and envvars["T3CODE_HOME"] == str(env.t3_home)
    assert envvars["PATH"].split(":")[0] == str(env.bin)
    assert sweep["StandardOutPath"] == str(env.state / "logs" / "sweep.log")
    assert (env.state / "logs").is_dir()
    uid = os.getuid()
    assert [c for c in env.launchctl_calls() if c[0] == "bootstrap"] == [
        ["bootstrap", f"gui/{uid}", str(agents / "org.example.pa.sweep.plist")],
        ["bootstrap", f"gui/{uid}", str(agents / "org.example.pa.cards.plist")]]

    # The card thread: its own workspace, project, thread on the worker model, and cards.json.
    assert "PA-CARD v1" in (env.cards_ws / "AGENTS.md").read_text()
    assert (env.cards_ws / "CLAUDE.md").read_text() == (env.cards_ws / "AGENTS.md").read_text()
    starts = [c for c in env.t3_calls() if c[:2] == ["thread", "start"]]
    assert "PA Cards" in starts[1] and "gpt-6-astra" in starts[1]
    assert "reasoningEffort=high" in starts[1] and starts[1][-2] == str(env.cards_ws)
    assert json.loads((env.config / "cards.json").read_text()) == {
        "projectId": "00000000-0000-4000-8000-0000000000aa",
        "threadId": "00000000-0000-4000-8000-000000000002",
        "workspaceRoot": str(env.cards_ws),
        "environmentId": "00000000-0000-4000-8000-0000000000ee"}
    assert 'Pin "PA Cards"' in capsys.readouterr().out

    # Unchanged and loaded: nothing is reloaded.
    n = len(env.launchctl_calls())
    assert init() == 0
    assert all(c[0] == "print" for c in env.launchctl_calls()[n:])


def test_kept_card_record_gains_a_later_environment_id(env):
    (env.t3_home / "userdata" / "environment-id").unlink()
    env.write_profile("[modules]\ncards = true\n")
    assert init() == 0
    assert json.loads((env.config / "cards.json").read_text())["environmentId"] is None
    (env.t3_home / "userdata" / "environment-id").write_text("00000000-0000-4000-8000-0000000000ef")
    assert init() == 0
    cards = json.loads((env.config / "cards.json").read_text())
    assert cards["environmentId"] == "00000000-0000-4000-8000-0000000000ef"
    assert cards["threadId"] == "00000000-0000-4000-8000-000000000002"


def test_sweep_waits_for_the_inbox_thread(env, capsys):
    env.write_profile("[modules]\nsweep = true\n")
    assert init("--no-thread") == 0
    assert env.launchctl_calls() == []
    assert "no Inbox thread is recorded yet" in capsys.readouterr().out


def test_disabled_module_is_unloaded_and_removed(env):
    path = env.write_profile("[modules]\nsweep = true\n")
    assert init() == 0
    plist = Path.home() / "Library" / "LaunchAgents" / "local.personal-agent.sweep.plist"
    assert plist.exists()
    path.write_text(path.read_text().replace("sweep = true", "sweep = false"))
    assert init() == 0
    assert not plist.exists()
    assert env.launchctl_calls()[-1] == ["bootout", f"gui/{os.getuid()}/local.personal-agent.sweep"]


def test_launch_agents_are_skipped_off_macos(env, monkeypatch, capsys):
    monkeypatch.setattr(setup, "IS_MACOS", False)
    env.write_profile("[modules]\nsweep = true\n")
    assert init() == 0
    assert env.launchctl_calls() == []
    assert "LaunchAgents need macOS" in capsys.readouterr().out


# --- hooks ---------------------------------------------------------------------

def _guard(env, language: str) -> Path:
    env.write_profile(f'[agent]\nlanguage = "{language}"\n')
    assert init("--no-thread") == 0
    return env.ws / ".claude" / "hooks" / "reply-guard.py"


def _run_guard(hook: Path, reply: str, *, transcript: Path | None = None, active: bool = False):
    payload = {"last_assistant_message": reply, "stop_hook_active": active,
               "transcript_path": str(transcript) if transcript else ""}
    p = subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), text=True,
                       capture_output=True, check=True)
    return json.loads(p.stdout) if p.stdout.strip() else None


# What T3 puts before a delegated task.
DELEGATED = ('[T3 Code: the agent in T3 thread "Ada Inbox" sent this message, not the user.]\n\n'
             "Act as the research sub-agent for this task.\n\n")
ENGLISH = "The report is ready and the three options are compared in the table below for you."


def test_reply_guard_blocks_an_english_reply_once(env):
    hook = _guard(env, "Simplified Chinese")
    decision = _run_guard(hook, ENGLISH)
    assert decision["decision"] == "block" and "Simplified Chinese" in decision["reason"]
    assert _run_guard(hook, ENGLISH, active=True) is None
    assert _run_guard(hook, "报告已完成，`pa sweep` 没有发现问题。") is None
    assert _run_guard(hook, "OK") is None  # too short to judge
    assert _run_guard(hook, "```\n" + ENGLISH + "\n```") is None  # code only


def test_reply_guard_skips_delegated_workers(env, tmp_path):
    hook = _guard(env, "Japanese")
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("\n".join(json.dumps(o) for o in [
        {"type": "user", "isMeta": True, "message": {"content": "meta"}},
        {"type": "user", "message": {"content": [{"type": "text",
                                                  "text": f"{DELEGATED}PA-TASK v1\nDo it."}]}},
    ]) + "\n")
    assert _run_guard(hook, ENGLISH, transcript=transcript) is None


def test_reply_guard_logs_counts_only(env):
    hook = _guard(env, "Russian")
    _run_guard(hook, ENGLISH)
    lines = (env.state / "replies.log").read_text().splitlines()
    entry = json.loads(lines[-1])
    assert set(entry) == {"at", "worker", "retry", "chars", "lines", "script", "latin", "blocked"}
    assert entry["blocked"] is True and entry["script"] == 0
    assert "report" not in lines[-1]


def test_reply_guard_does_nothing_for_latin_languages(env):
    hook = _guard(env, "German")
    assert _run_guard(hook, ENGLISH) is None
    assert not (env.state / "replies.log").exists()


def test_post_compact_restates_the_contract(env):
    env.write_profile('[agent]\nname = "Ada"\nlanguage = "Korean"\nreply_max_lines = 4\n')
    assert init("--no-thread") == 0
    out = subprocess.run(["/bin/sh", str(env.ws / ".claude" / "hooks" / "post-compact.sh")],
                         capture_output=True, text=True, check=True).stdout
    assert "this thread is Ada" in out and "in Korean, at most 4 lines" in out


def _run_memory_hook(env, event, payload):
    settings = json.loads((env.ws / ".claude/settings.json").read_text())
    entry, = settings["hooks"][event]
    if event == "SessionStart":
        assert entry["matcher"] == "compact"
    hook, = entry["hooks"]
    process = subprocess.run(["/bin/sh", "-c", hook["command"]], input=json.dumps(payload),
                             env={**os.environ, "CLAUDE_PROJECT_DIR": str(env.ws)},
                             text=True, capture_output=True, check=True)
    assert process.stderr == ""
    return process.stdout


@pytest.mark.parametrize("role", ["front", "worker", "unknown", "summary"])
def test_only_front_sees_open_tasks_and_size_warnings(env, role):
    env.write_profile()
    assert init("--no-thread") == 0
    transcript = env.root / "session.jsonl"
    if role == "summary":
        transcript.write_text(json.dumps(
            {"type": "user", "isCompactSummary": True, "message": {"content": "Earlier work"}}))
    elif role != "unknown":
        prompt = "PA-SETUP v1" if role == "front" else f"{DELEGATED}PA-TASK v1"
        transcript.write_text("\n".join(json.dumps(o) for o in [
            {"type": "user", "isMeta": True, "message": {"content": "meta"}},
            {"type": "user", "message": {"content": [{"type": "text", "text": prompt}]}},
        ]))
    tasks = env.ws / "private/tasks.md"
    tasks.write_text("- Check prices.\n")
    payload = {"transcript_path": str(transcript)}
    out = _run_memory_hook(env, "SessionStart", payload)
    assert ("Check prices" in out) == (role == "front")
    (env.ws / "MEMORY.md").write_text("é" * 5001)
    tasks.write_text("z" * 5002)
    out = _run_memory_hook(env, "PostToolUse", payload)
    if role == "front":
        result = json.loads(out)["hookSpecificOutput"]
        assert result["hookEventName"] == "PostToolUse"
        note = result["additionalContext"]
        assert "MEMORY.md" in note and "private/tasks.md" in note
        assert "5,001" in note and "5,002" in note and "shorten" in note.lower()
        assert "zzz" not in note
    else:
        assert out == ""


@pytest.mark.parametrize("prompt, thread, expected", [
    ("What does the PA-TASK v1 line do?", None, "front"),
    ("Context handoff (full_thread_summary):\nPA-TASK v1\nCheck prices.", None, "unknown"),
    ("Context handoff (full_thread_summary):\nPA-TASK v1\nCheck prices.", "thread:child", "unknown"),
    ("Context handoff (full_thread_summary):\nPA-TASK v1\nCheck prices.", "thread:inbox", "front")])
def test_the_first_task_sets_the_role(env, prompt, thread, expected):
    env.write_profile()
    assert init("--no-thread") == 0
    (env.config / "inbox.json").write_text(json.dumps({"threadId": "thread:inbox"}))
    transcript = env.root / "session.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": prompt}}))
    environ = {k: v for k, v in os.environ.items() if k != "T3CODE_THREAD_ID"}
    p = subprocess.run([sys.executable, "-B", str(env.ws / ".claude/hooks/pa_role.py")],
                       input=json.dumps({"transcript_path": str(transcript)}), text=True,
                       env=environ | ({"T3CODE_THREAD_ID": thread} if thread else {}),
                       capture_output=True, check=True)
    assert p.stdout == f"{expected}\n"


def test_cap_counts_characters_of_just_changed_files_and_ignores_bad_input(env):
    env.write_profile()
    assert init("--no-thread") == 0
    transcript = env.root / "session.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": "Hello"}}))
    memory = env.ws / "MEMORY.md"
    payload = {"transcript_path": str(transcript)}
    memory.write_text("é" * 5000)
    assert _run_memory_hook(env, "PostToolUse", payload) == ""
    memory.write_text("é" * 5001)
    assert "MEMORY.md" in _run_memory_hook(env, "PostToolUse", payload)
    os.utime(memory, (1, 1))
    assert _run_memory_hook(env, "PostToolUse", payload) == ""
    for event in ("SessionStart", "PostToolUse"):
        assert "MEMORY.md" not in _run_memory_hook(env, event, None)


def test_memory_snapshot_commits_memory_only_when_changed(env):
    env.write_profile()
    assert init("--no-thread") == 0
    hook = env.ws / ".claude" / "hooks" / "memory-snapshot.sh"
    run = {"env": {**os.environ, "CLAUDE_PROJECT_DIR": str(env.ws)}, "check": True}
    with (env.ws / "MEMORY.md").open("a") as f:
        f.write("- Prefers short answers (said 2026-01-02).\n")
    (env.ws / "knowledge" / "garden.md").write_text("- Water on Fridays.\n")
    (env.ws / "private/tasks.md").write_text("- Check prices.\n")
    (env.ws / "scratch.txt").write_text("not memory\n")
    transcript = env.root / "worker.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": f"{DELEGATED}PA-TASK v1"}}))
    before = env.commits()
    subprocess.run(["/bin/sh", str(hook)], input=json.dumps({"transcript_path": str(transcript)}),
                   text=True, **run)
    assert env.commits() == before  # A worker leaves the front model's edits alone.
    subprocess.run(["/bin/sh", str(hook)], **run)
    assert env.commits()[0] == "memory: snapshot"
    assert git(env.ws, "show", "--name-only", "--format=", "HEAD").splitlines() == [
        "MEMORY.md", "knowledge/garden.md", "private/tasks.md"]
    assert "scratch.txt" not in git(env.ws, "ls-files")
    count = len(env.commits())
    subprocess.run(["/bin/sh", str(hook)], **run)
    assert len(env.commits()) == count
    # The user can keep a task list without any topic notes.
    git(env.ws, "rm", "-qr", "knowledge")
    git(env.ws, "commit", "-qm", "Remove notes")
    (env.ws / "private/tasks.md").write_text("## Open tasks\n")
    subprocess.run(["/bin/sh", str(hook)], **run)
    assert git(env.ws, "show", "HEAD:private/tasks.md") == "## Open tasks"
    (env.ws / "knowledge").mkdir()
    (env.ws / "private/tasks.md").write_text("- Compare desks.\n")
    subprocess.run(["/bin/sh", str(hook)], **run)
    assert git(env.ws, "show", "HEAD:private/tasks.md") == "- Compare desks."
    # Outside a git workspace it stays silent and succeeds.
    p = subprocess.run(["/bin/sh", str(hook)], env={**os.environ, "CLAUDE_PROJECT_DIR": str(env.root)},
                       capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout == "" and p.stderr == ""
