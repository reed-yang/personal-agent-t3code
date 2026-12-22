"""The daily brief: the last 24 hours of threads and workflows, open decisions and health.

`build` is pure; `render_html` turns its result into one mobile-sized page; `receipt`
records that a scheduled brief ran, for the sweep's missed-run check.
"""
import datetime as dt
import html
import json
from collections import Counter
from pathlib import Path

WINDOW = dt.timedelta(hours=24)
DUE_TOLERANCE = dt.timedelta(minutes=10)
ATTENTION = ("paused", "stopped", "cancelled")
WAITING = ("waiting_for_input", "waiting_for_approval")


def _parse(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def build(latest_sweep: dict | None, threads: dict[str, list[dict]], projects: list[dict],
          runs: list[dict], relay_open: list[dict], *, now: dt.datetime) -> dict:
    start = now - WINDOW
    titles = {p["id"]: p.get("title") or p["id"] for p in projects}
    recent = [t for listed in threads.values() for t in listed
              if (_parse(t.get("updatedAt")) or start) > start]
    by_status = Counter(t.get("status") for t in recent)
    item = lambda t: {"title": t.get("title"), "project": titles.get(t.get("projectId"), t.get("projectId")),  # noqa: E731
                      "link": t.get("link")}
    recent_runs = [r for r in runs if (_parse(r.get("updatedAt")) or start) > start]
    return {
        "window": {"from": _iso(start), "to": _iso(now)},
        "threads": {"completed": by_status.get("completed", 0),
                    "interrupted": by_status.get("interrupted", 0),
                    "failed": [item(t) for t in recent if t.get("status") == "failed"],
                    "waiting": [item(t) for t in recent if t.get("status") in WAITING]},
        "workflows": {"by_status": dict(Counter(r.get("status") for r in recent_runs)),
                      "attention": [{"title": r.get("title"), "status": r.get("status"),
                                     "detail": r.get("detail")}
                                    for r in recent_runs if r.get("status") in ATTENTION]},
        "decisions": [{"title": d.get("title"), "deadline": d.get("deadline"), "state": d.get("state")}
                      for d in relay_open],
        "health": [{"id": f["id"], "severity": f["severity"], "summary": f["summary"]}
                   for f in (latest_sweep or {}).get("findings", []) if f["severity"] in ("high", "medium")],
        "sweptAt": (latest_sweep or {}).get("sweptAt"),
    }


def receipt(state_dir: Path, due: str, *, now: dt.datetime, task_id: str = "daily-brief") -> dict:
    """Record that the run due at the latest `due` (HH:MM local) happened; once per due time."""
    hh, mm = (int(x) for x in due.split(":")) if due.count(":") == 1 else (-1, -1)
    if not (0 <= hh < 24 and 0 <= mm < 60):
        raise ValueError(f"due time must be HH:MM, got {due!r}")
    at = dt.datetime.combine(now.date(), dt.time(hh, mm), tzinfo=now.tzinfo)
    if at > now + DUE_TOLERANCE:
        at -= dt.timedelta(days=1)
    key = at.strftime("%Y-%m-%dT%H:%M")
    path = Path(state_dir) / "receipts" / f"{task_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = path.read_text().splitlines() if path.exists() else []
    if any(json.loads(line).get("dueAt") == key for line in seen if line.strip()):
        return {"dueAt": key, "new": False}
    with open(path, "a") as f:
        f.write(json.dumps({"dueAt": key, "at": _iso(now)}) + "\n")
    return {"dueAt": key, "new": True}


def render_html(b: dict) -> str:
    e = html.escape
    local = lambda s: _parse(s).astimezone().strftime("%m-%d %H:%M") if s else "—"  # noqa: E731

    def items(rows, fmt):
        return "<ul>" + "".join(f"<li>{fmt(r)}</li>" for r in rows) + "</ul>" if rows else "<p class=m>none</p>"

    t, w = b["threads"], b["workflows"]
    suggestion = ""
    if change := b.get("improvement"):
        suggestion = f"<h2>Suggested improvement</h2><p>{e(change['name'])} — {e(change['expected'])}</p>"
    link = lambda r: (f"<a href='{e(r['link'])}'>{e(r['title'] or '')}</a>" if r.get("link")  # noqa: E731
                      else e(r.get("title") or "")) + f" <span class=m>{e(r.get('project') or '')}</span>"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Daily brief</title>
<style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#6e6e73;--line:#d2d2d7;--accent:#0a66c2;--bad:#c62828}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1c1c1e;--fg:#f5f5f7;--muted:#a1a1a6;--line:#3a3a3c;--accent:#4ea1ff;--bad:#ff6b6b}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,system-ui,sans-serif;max-width:390px}}
h1{{font-size:18px;margin:0 0 4px}} h2{{font-size:15px;margin:16px 0 4px;border-top:1px solid var(--line);padding-top:10px}}
.m{{color:var(--muted);font-size:13px}} ul{{padding-left:18px;margin:4px 0}} a{{color:var(--accent)}} .bad{{color:var(--bad)}}
</style></head><body>
<h1>Daily brief</h1>
<div class=m>{e(local(b['window']['from']))} → {e(local(b['window']['to']))}</div>
<h2>Threads</h2>
<p>completed {t['completed']} · interrupted {t['interrupted']} · <span class=bad>failed {len(t['failed'])}</span> · waiting for you {len(t['waiting'])}</p>
{items(t['failed'], link) if t['failed'] else ''}{items(t['waiting'], link) if t['waiting'] else ''}
<h2>Workflows</h2>
<p>{e(' · '.join(f'{k} {v}' for k, v in sorted(w['by_status'].items())) or 'none')}</p>
{items(w['attention'], lambda r: f"{e(r['title'] or '')} <span class=m>{e(r['status'])}: {e(r.get('detail') or '')}</span>") if w['attention'] else ''}
<h2>Decisions</h2>
{items(b['decisions'], lambda d: f"{e(d['title'] or '')} <span class=m>deadline {e(local(d.get('deadline')))}</span>")}
<h2>Health</h2>
{items(b['health'], lambda f: f"<span class={'bad' if f['severity'] == 'high' else 'm'}>[{e(f['severity'])}]</span> {e(f['summary'])}")}
<div class=m>swept {e(local(b.get('sweptAt')))}</div>
{suggestion}
</body></html>"""
