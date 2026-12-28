import datetime as dt

import pytest

from personal_agent import brief

UTC = dt.timezone.utc
LOCAL = dt.timezone(dt.timedelta(hours=1))
NOW = dt.datetime(2026, 12, 3, 8, 0, 30, tzinfo=LOCAL)
HOUR = dt.timedelta(hours=1)


def utc(t):
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def thread(tid, status, age_hours, title=None, waiting=False):
    return {"threadId": tid, "title": title or tid, "status": status, "projectId": "p1", "waitingForInput": waiting,
            "link": f"https://example.com/threads/{tid}", "updatedAt": utc(NOW - age_hours * HOUR)}


PROJECTS = [{"id": "p1", "title": "Garden planner", "workspaceRoot": "/work/garden"}]
THREADS = {"p1": [thread("a", "completed", 2), thread("b", "completed", 30),
                  thread("c", "failed", 5, "Import seed list"), thread("d", "interrupted", 1),
                  thread("e", "running", 3, "Pick a layout", waiting=True), thread("f", "waiting", 3)]}
RUNS = [{"runId": "r1", "workflow": "relay-toy", "title": "Checkpoint: go?", "status": "completed",
         "detail": None, "updatedAt": utc(NOW - 2 * HOUR)},
        {"runId": "r2", "workflow": "fix", "title": "Fix flaky test", "status": "paused",
         "detail": "step build failed", "updatedAt": utc(NOW - 3 * HOUR)},
        {"runId": "r3", "workflow": "fix", "title": "Old", "status": "stopped", "detail": "x",
         "updatedAt": utc(NOW - 40 * HOUR)}]


def build(latest=None):
    return brief.build(latest or {"findings": [{"id": "doctor:x", "severity": "high", "summary": "bad"}]},
                       THREADS, PROJECTS, RUNS, [{"runId": "r9", "title": "Continue?", "state": "presented",
                                                  "wait": "decide", "version": 2,
                                                  "deadline": utc(NOW + HOUR)}], now=NOW)


def test_window_counts():
    b = build()
    assert b["threads"]["completed"] == 1 and b["threads"]["interrupted"] == 1
    assert [t["title"] for t in b["threads"]["waiting"]] == ["Pick a layout"]
    assert b["workflows"]["by_status"] == {"completed": 1, "paused": 1}


def test_failures_are_listed_with_title_and_project():
    b = build()
    assert b["threads"]["failed"] == [{"title": "Import seed list", "project": "Garden planner",
                                       "link": "https://example.com/threads/c"}]
    assert b["workflows"]["attention"] == [{"title": "Fix flaky test", "status": "paused",
                                            "detail": "step build failed"}]
    assert b["decisions"] == [{"title": "Continue?", "deadline": utc(NOW + HOUR), "state": "presented",
                               "runId": "r9", "wait": "decide", "version": 2}]
    assert b["health"][0]["id"] == "doctor:x"


def test_low_findings_are_left_out():
    b = build(latest={"findings": [{"id": "x", "severity": "low", "summary": "minor"}], "sweptAt": None})
    assert b["health"] == [] and b["sweptAt"] is None


def test_html_has_every_section_and_escapes_titles():
    b = build()
    b["threads"]["failed"][0]["title"] = "<b>bold</b>"
    page = brief.render_html(b)
    for heading in ("Threads", "Workflows", "Decisions", "Health"):
        assert f"<h2>{heading}</h2>" in page
    assert "&lt;b&gt;bold&lt;/b&gt;" in page and "<b>bold</b>" not in page
    assert "Fix flaky test" in page and "[high]" in page
    assert len(page) < 512_000


def test_empty_brief_says_none():
    b = brief.build(None, {}, [], [], [], now=NOW)
    page = brief.render_html(b)
    assert b["threads"]["completed"] == 0 and b["health"] == [] and b["decisions"] == []
    assert "<h2>Decisions</h2>\n<p class=m>none</p>" in page


def test_receipt_written_once_per_due_time(tmp_path):
    first = brief.receipt(tmp_path, "08:00", now=NOW)
    again = brief.receipt(tmp_path, "08:00", now=NOW + dt.timedelta(minutes=5))
    assert first["dueAt"] == "2026-12-03T08:00" and first["new"] is True and again["new"] is False
    lines = (tmp_path / "receipts" / "daily-brief.jsonl").read_text().splitlines()
    assert len(lines) == 1
    # Before 08:00 the latest due time is yesterday's.
    early = brief.receipt(tmp_path, "08:00", now=NOW - 2 * HOUR)
    assert early["dueAt"] == "2026-12-02T08:00"


@pytest.mark.parametrize("bad", ["8", "25:00", "08:61"])
def test_receipt_rejects_bad_times(tmp_path, bad):
    with pytest.raises(ValueError):
        brief.receipt(tmp_path, bad, now=NOW)
