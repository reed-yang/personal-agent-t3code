"""Private capability changes with local Git history and no provider."""
import json
from pathlib import Path

import pytest

from personal_agent import paths
from personal_agent.__main__ import main
from tests.gitutil import git

EXAMPLE = Path(__file__).parents[1] / "examples" / "research"
INPUT = '[{"ref": "blog-a@1", "status": "recaptured"}]'


@pytest.fixture
def pa(capsys):
    def invoke(*args, ok=True):
        code = main(["improve", *map(str, args)])
        output = capsys.readouterr()
        assert code == (0 if ok else 1), output
        return json.loads(output.out)
    return invoke


def record(pa, ref="task-1", name="report", kind="correction"):
    return pa("record", name, "--observed", "Same text triggers review", "--expected", "Review changed text",
              "--kind", kind, "--ref", ref)


def edit(folder, code=None):
    folder = Path(folder)
    (folder / "main.py").write_text(code or (EXAMPLE / "improved.py").read_text())
    git(folder, "commit", "-qam", "Update report")
    return git(folder, "rev-parse", "HEAD")


@pytest.fixture
def change(pa):
    pa("init", "report", EXAMPLE)
    task = record(pa)
    work = pa("prepare", task["id"])
    return task["id"], Path(work["workspace"])


def test_scoped_change_and_undo(pa, change):
    key, folder = change
    assert list(p.name for p in folder.iterdir() if p.name != ".git") == ["main.py"]
    assert pa("prepare", key)["workspace"] == str(folder)
    rev = edit(folder)
    baseline = pa("run", "report", "--input", INPUT)
    assert baseline["output"]["review"] == ["blog-a@1"]
    pa("activate", key, "--reviewed", rev, ok=False)
    checked = pa("check", key, "--reviewed", rev)
    assert checked["baselineFailed"] == ["same-blog-text", "mixed-draft"]
    assert checked["candidateFailed"] == [] and checked["cases"] == 6
    assert pa("run", "report", "--input", INPUT) == baseline
    args = ("activate", key, "--reviewed", rev)
    assert pa(*args)["active"] == pa(*args)["active"] == rev
    assert pa("run", "report", "--input", INPUT)["output"] == {"review": [], "unverified": []}
    assert pa("status", key)["expected"] == "Review changed text"
    preference = paths.config_dir() / "later.txt"
    preference.parent.mkdir(exist_ok=True, parents=True)
    preference.write_text("keep")
    (folder / "main.py").write_text("raise RuntimeError()")
    assert pa("run", "report", "--input", INPUT)["revision"] == rev
    assert pa("undo", key)["active"] == baseline["revision"]
    assert pa("run", "report", "--input", INPUT) == baseline
    assert preference.read_text() == "keep"
    pa(*args, ok=False)


def test_inferred_lessons_need_independent_evidence(pa):
    first = record(pa, kind="lesson")
    assert first["state"] == "observing"
    assert record(pa, kind="lesson") == first
    assert record(pa, name="elsewhere", kind="lesson")["id"] != first["id"]
    pa("prepare", first["id"], ok=False)
    second = record(pa, "task-2", kind="lesson")
    assert second["id"] == first["id"] and second["state"] == "proposed"
    assert pa("dismiss", first["id"])["state"] == "dismissed"
    assert record(pa, "task-2", kind="lesson")["state"] == "dismissed"
    assert record(pa, "task-3", kind="lesson")["id"] != first["id"]


def test_the_owners_correction_upgrades_a_lesson_from_the_same_task(pa):
    first = record(pa, kind="lesson")
    after = record(pa, kind="correction")
    assert after["id"] == first["id"] and after["state"] == "proposed"
    assert [(e["ref"], e["kind"]) for e in after["evidence"]] == [("task-1", "correction")]


def test_errors_name_what_is_missing(pa, change):
    assert pa("run", "nothing", "--input", "{}", ok=False)["error"] == "unknown tool or change: nothing"
    assert pa("status", "nothing", ok=False)["error"] == "unknown tool or change: nothing"


def test_failed_or_unreviewed_script_stays_inactive(pa, change):
    key, folder = change
    before = pa("run", "report", "--input", INPUT)
    rev = edit(folder, 'import sys\nsys.exit(2)\n')
    pa("check", key, "--reviewed", rev[:8], ok=False)
    result = pa("check", key, "--reviewed", rev, ok=False)
    assert result["state"] == "failed" and len(result["candidateFailed"]) == 6
    pa("activate", key, "--reviewed", rev, ok=False)
    assert pa("run", "report", "--input", INPUT) == before


def test_rejects_moving_candidate_and_stale_base(pa, change):
    key, folder = change
    reviewed = edit(folder)
    pa("check", key, "--reviewed", reviewed)
    changed = edit(folder, "# different\n" + (folder / "main.py").read_text())
    pa("activate", key, "--reviewed", reviewed, ok=False)
    pa("activate", key, "--reviewed", changed, ok=False)
    pa("check", key, "--reviewed", changed)
    other = pa("record", "report", "--ref", "task-2", "--observed", "Missing text",
               "--expected", "Keep references")["id"]
    other_rev = edit(pa("prepare", other)["workspace"])
    pa("check", other, "--reviewed", other_rev)
    pa("activate", key, "--reviewed", changed)
    assert "record it again" in pa("activate", other, "--reviewed", other_rev, ok=False)["error"]
    assert pa("run", "report", "--input", INPUT)["revision"] == changed


def test_extra_cases_are_frozen_and_undo_respects_later_changes(pa, change, tmp_path):
    key, folder = change
    first = edit(folder)
    pa("check", key, "--reviewed", first)
    pa("activate", key, "--reviewed", first)
    second = record(pa, "task-2")["id"]
    cases = tmp_path / "extra.json"
    cases.write_text(json.dumps([{"name": "extra", "input": [{"ref": "p", "status": "retracted"}],
                                  "expected": {"review": ["p"], "unverified": []}}]))
    work = Path(pa("prepare", second, "--cases", cases)["workspace"])
    cases.write_text("[]")
    rev = edit(work, (work / "main.py").read_text().replace(
        'status == "changed"', 'status in ("changed", "retracted")'))
    result = pa("check", second, "--reviewed", rev)
    assert result["cases"] == 7 and result["baselineFailed"] == ["extra"]
    pa("activate", second, "--reviewed", rev)
    pa("undo", key, ok=False)
    assert pa("undo", second)["active"] == first
    assert pa("undo", key)["active"] != first


def test_a_passing_baseline_is_inconclusive(pa, change):
    key, folder = change
    rev = edit(folder)
    pa("check", key, "--reviewed", rev)
    pa("activate", key, "--reviewed", rev)
    next_id = record(pa, "task-2")["id"]
    work = Path(pa("prepare", next_id)["workspace"])
    new = edit(work, "# same behavior\n" + (work / "main.py").read_text())
    result = pa("check", next_id, "--reviewed", new, ok=False)
    assert result["state"] == "inconclusive"
    pa("activate", next_id, "--reviewed", new, ok=False)


def test_only_main_may_change(pa, change):
    key, work = change
    (work / "cases.json").write_text("[]")
    git(work, "add", ".")
    rev = edit(work)
    assert "only main.py" in pa("check", key, "--reviewed", rev, ok=False)["error"]
    pa("activate", key, "--reviewed", rev, ok=False)


@pytest.mark.parametrize("name", ["", "../other", "a/b", ".git"])
def test_invalid_names_never_create_a_repo(pa, name):
    pa("init", name, EXAMPLE, ok=False)
    assert pa("status")["active"] == {}


def test_missing_or_empty_evidence_is_not_a_proposal(pa):
    pa("record", "report", "--ref", " ", "--observed", "partial", "--expected", "complete", ok=False)
    assert not pa("status")["changes"]


def test_repeated_correction_cannot_become_an_implicit_approval(pa, change):
    key, _ = change
    assert record(pa)["id"] == key
    assert record(pa, ref="task-2")["state"] == "prepared"
    assert len(pa("status", key)["evidence"]) == 2
    assert "extra" not in record(pa)


def test_case_names_must_be_unique(pa, tmp_path):
    (tmp_path / "main.py").write_text("pass")
    (tmp_path / "cases.json").write_text(json.dumps([{"name": "dup", "input": {}, "expected": {}}] * 2))
    pa("init", "report", tmp_path, ok=False)
    assert not pa("status")["active"]


def test_dirty_worktree_cannot_be_activated(pa, change):
    key, folder = change
    rev = edit(folder)
    pa("check", key, "--reviewed", rev)
    (folder / "main.py").write_text("print(1)")
    pa("activate", key, "--reviewed", rev, ok=False)
    assert pa("run", "report", "--input", INPUT)["revision"] != rev


def test_dismissal_during_replay_wins(pa, change, monkeypatch):
    from personal_agent import improve

    key, folder = change
    rev = edit(folder)
    original = improve._failed

    def dismiss_first(code, cases):
        monkeypatch.setattr(improve, "_failed", original)
        pa("dismiss", key)
        return original(code, cases)

    monkeypatch.setattr(improve, "_failed", dismiss_first)
    pa("check", key, "--reviewed", rev, ok=False)
    assert pa("status", key)["state"] == "dismissed"
    pa("activate", key, "--reviewed", rev, ok=False)


def test_reviewed_tool_receives_neither_real_home_nor_caller_environment(pa, tmp_path, monkeypatch):
    monkeypatch.setenv("EXAMPLE_PRIVATE_VALUE", "sensitive")
    (tmp_path / "main.py").write_text(
        'import json, os\nprint(json.dumps([os.getenv("EXAMPLE_PRIVATE_VALUE"), os.path.expanduser("~")]))\n')
    (tmp_path / "cases.json").write_text((EXAMPLE / "cases.json").read_text())
    pa("init", "env", tmp_path)
    value, home = pa("run", "env", "--input", "{}")["output"]
    assert value is None and Path(home) != Path.home()


def test_brief_includes_one_actionable_proposal_without_evidence(pa, capsys, monkeypatch):
    from tests.test_cli import fake_doctor
    fake_doctor(monkeypatch, {})

    def brief():
        assert main(["brief", "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    record(pa, kind="lesson")
    assert "improvement" not in brief()
    c = pa("record", "second", "--ref", "private-local-ref", "--observed", "empty",
           "--expected", "Keep <matches>")
    record(pa, "task-2", kind="lesson")
    report = brief()
    assert report["improvement"] == {"name": "second", "id": c["id"], "expected": "Keep <matches>"}
    page = Path(report["html"]).read_text()
    assert "Keep &lt;matches&gt;" in page and "private-local-ref" not in page
    pa("dismiss", c["id"])
    assert brief()["improvement"]["name"] == "report"
