"""Track private corrections and switch one reviewed, single-file capability at a time."""
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import paths
from .registry import command

EDITABLE = ("prepared", "verified", "inconclusive", "failed")


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def suggestion(state_dir):
    """The newest pending proposal. Leave the evidence and fixtures private."""
    data = paths.read_json(state_dir / "improve" / "state.json", {"changes": {}})
    for c in reversed(data["changes"].values()):
        if c["state"] == "proposed":
            return {k: c[k] for k in ("id", "name", "expected")}


@contextmanager
def _store(root):
    """Serialize changes to the private ledger. Never hold its lock while running scripts."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = root / "state.json"
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = paths.read_json(file, {"tools": {}, "changes": {}})
        before = json.dumps(data)
        yield data["tools"], data["changes"]
        after = json.dumps(data)
        if after != before:
            paths.write_atomic(file, after + "\n", mode=0o600)


def _git(repo, *args):
    p = subprocess.run(["git", "--no-replace-objects", "-C", str(repo), *args], text=True, capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=20,
                       env={"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                            "GIT_CONFIG_GLOBAL": os.devnull})
    if p.returncode:
        raise ValueError(p.stderr.strip()[-400:] or "git command failed")
    return p.stdout


def _cases(path, previous=()):
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected a nonempty list of offline cases")
    names = {case["name"] for case in previous}
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("name"), str)
                or not row["name"].strip() or not {"input", "expected"} <= row.keys()):
            raise ValueError("each case needs a name, input and expected output")
        if row["name"] in names:
            raise ValueError("case names must be unique")
        names.add(row["name"])
    return rows


def _init(root, name, source):
    """Import only the explicitly selected baseline. The checkout is never the runtime."""
    cases = _cases(source / "cases.json")
    script = (source / "main.py").read_text()
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        _git(repo, "init", "-q")
        _git(repo, "config", "user.name", "Personal Agent")
        _git(repo, "config", "user.email", "pa@localhost")
        (repo / "main.py").write_text(script)
        _git(repo, "add", "main.py")
        _git(repo, "commit", "-qm", "Import private baseline")
        revision = _git(repo, "rev-parse", "HEAD").strip()
        (root / "repos").mkdir(exist_ok=True)
        repo.rename(root / "repos" / name)
    return {"active": revision, "cases": cases}


def _record(changes, args, active):
    if not all((args.ref, args.observed, args.expected)):
        raise ValueError("provide a task reference, observation and expectation")
    matching = [c for c in changes.values() if c["name"] == args.name
                and c["observed"] == args.observed and c["expected"] == args.expected]
    for c in matching:
        for e in c["evidence"]:
            if e["ref"] == args.ref:
                if c["state"] == "observing" and args.kind != "lesson":
                    e["kind"], c["state"] = args.kind, "proposed"
                return c
    if matching and matching[-1]["state"] in ("observing", "proposed", *EDITABLE):
        c = matching[-1]
    else:
        key = uuid.uuid4().hex[:12]
        c = changes[key] = {"id": key, "name": args.name, "observed": args.observed,
                            "expected": args.expected, "evidence": [], "state": "observing"}
    c["evidence"].append({"kind": args.kind, "ref": args.ref, "at": _now(), "revision": active})
    if c["state"] == "observing" and (args.kind != "lesson" or len(c["evidence"]) >= 2):
        c["state"] = "proposed"
    return c


def _execute(code, value):
    # Only run reviewed code. A clean interpreter and temporary HOME are not a sandbox.
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "main.py"
        script.write_text(code)
        p = subprocess.run([sys.executable, "-I", "-S", str(script)], cwd=tmp, timeout=5,
                           env={"HOME": tmp, "PATH": os.defpath}, input=json.dumps(value),
                           text=True, capture_output=True)
        if p.returncode:
            raise ValueError(f"capability exited with status {p.returncode}")
        return json.loads(p.stdout)


def _failed(code, cases):
    failed = []
    for case in cases:
        try:
            actual = _execute(code, case["input"])
            if json.dumps(actual, sort_keys=True) == json.dumps(case["expected"], sort_keys=True):
                continue
        except (ValueError, subprocess.TimeoutExpired):
            pass
        failed.append(case["name"])
    return failed


def _reviewed(root, change, tool, reviewed):
    if change["state"] not in EDITABLE:
        raise ValueError("prepare this change before review")
    base = change["base"]
    if tool["active"] != base:
        raise ValueError("active version changed; dismiss this change and record it again with a new reference")
    folder = root / "work" / change["id"]
    if _git(folder, "rev-parse", "HEAD").strip() != reviewed or _git(folder, "status", "--porcelain"):
        raise ValueError("review the clean candidate's full commit ID")
    _git(folder, "merge-base", "--is-ancestor", base, reviewed)
    if _git(folder, "diff", "--name-only", base, reviewed).splitlines() != ["main.py"]:
        raise ValueError("the candidate must change only main.py")
    if not _git(folder, "ls-tree", reviewed, "main.py").startswith("100644 blob "):
        raise ValueError("main.py must be a regular file")


def _check(root, args):
    with _store(root) as (tools, changes):
        c = changes[args.id]
        tool = tools[c["name"]]
        _reviewed(root, c, tool, args.reviewed)
        repo = root / "repos" / c["name"]
        cases = tool["cases"] + c["extra"]
        baseline = _git(repo, "show", c["base"] + ":main.py")
        candidate = _git(repo, "show", args.reviewed + ":main.py")
    before, after = _failed(baseline, cases), _failed(candidate, cases)
    with _store(root) as (tools, changes):
        c = changes[args.id]
        # Another task may have changed the base or candidate during replay.
        _reviewed(root, c, tools[c["name"]], args.reviewed)
        state = "failed" if after else "verified" if before else "inconclusive"
        c.update(state=state, checkedAt=_now(), revision=args.reviewed,
                 baselineFailed=before, candidateFailed=after, cases=len(cases))
        return c


def _change(root, c, tool, args):
    action, state = args.action, c["state"]
    if action == "dismiss" and state not in ("applied", "undone"):
        c["state"] = "dismissed"
        return c
    if not tool:
        raise ValueError("initialize this private capability first")
    repo = root / "repos" / c["name"]
    folder = root / "work" / c["id"]
    if action == "prepare" and state in ("proposed", *EDITABLE):
        if state == "proposed":
            extra = _cases(args.cases, tool["cases"]) if args.cases else []
            c.update(base=tool["active"], extra=extra, state="prepared")
            _git(repo, "worktree", "add", "-q", "-b", "change/" + c["id"],
                 str(folder), c["base"])
        elif args.cases and _cases(args.cases) != c["extra"]:
            raise ValueError("this change already has a frozen test set")
        return {"id": c["id"], "base": c["base"], "workspace": str(folder)}
    if action == "undo" and state == "applied" and tool["active"] == c["revision"]:
        tool["active"] = c["base"]
        tool["cases"] = tool["cases"][:c["priorCases"]]
        c.update(state="undone", undoneAt=_now())
        return {"id": c["id"], "active": tool["active"]}
    if action == "activate" and state == "applied" and tool["active"] == args.reviewed == c["revision"]:
        return {"id": c["id"], "active": args.reviewed}
    if action != "activate" or state != "verified" or args.reviewed != c["revision"]:
        raise ValueError(f"cannot {action} a change in state {state}")
    _reviewed(root, c, tool, args.reviewed)
    # Keep the selected commit reachable even if its working branch moves.
    _git(repo, "update-ref", "refs/pa/" + c["id"], args.reviewed)
    c.update(state="applied", appliedAt=_now(), priorCases=len(tool["cases"]))
    tool["active"] = args.reviewed
    tool["cases"].extend(c["extra"])
    return {"id": c["id"], "active": tool["active"]}


def _dispatch(args):
    root = paths.state_dir().absolute() / "improve"
    action = args.action
    if action == "check":
        return _check(root, args)
    with _store(root) as (tools, changes):
        if action == "status":
            if not args.id:
                return {"active": {k: t["active"] for k, t in tools.items()},
                        "changes": [{"id": c["id"], "name": c["name"], "state": c["state"],
                                     "expected": c["expected"], "revision": c.get("revision")}
                                    for c in reversed(changes.values())]}
            c = changes[args.id]
            return {**c, "active": tools.get(c["name"], {}).get("active")}
        if action in ("init", "record", "run"):
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", args.name):
                raise ValueError("use a short lowercase capability name starting with a letter")
            if action == "record":
                return _record(changes, args, tools.get(args.name, {}).get("active"))
            if action == "init":
                if args.name in tools:
                    raise ValueError("already initialized")
                tools[args.name] = _init(root, args.name, args.source)
                return {"active": tools[args.name]["active"]}
            revision = tools[args.name]["active"]
            code = _git(root / "repos" / args.name, "show", revision + ":main.py")
        else:
            c = changes[args.id]
            return _change(root, c, tools.get(c["name"]), args)
    return {"revision": revision, "output": _execute(code, json.loads(args.input))}


@command("improve")
def _improve(p):
    p.description = ("Keep corrections private, prepare a Git worktree, replay trusted JSON tools and "
                     "select a reviewed commit. Runs local Python with your permissions. No sandbox.")
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="import a trusted private main.py and cases.json")
    init.add_argument("name")
    init.add_argument("source", type=Path)
    record = sub.add_parser("record", help="save a scoped correction or failure")
    record.add_argument("name")
    record.add_argument("--kind", choices=("correction", "failure", "lesson"), default="correction")
    for flag in ("ref", "observed", "expected"):
        record.add_argument("--" + flag, type=str.strip, required=True)
    sub.add_parser("status", help="show active versions and changes, or explain one ID").add_argument("id", nargs="?")
    actions = {"prepare": "create an isolated worktree with frozen cases",
               "dismiss": "close a proposal without changing the active version",
               "check": "run baseline and reviewed code against the same cases",
               "activate": "use this verified commit for new calls",
               "undo": "restore the previous version of the active change"}
    for action, help_text in actions.items():
        sp = sub.add_parser(action, help=help_text)
        sp.add_argument("id")
        if action == "prepare":
            sp.add_argument("--cases", type=Path, help="additional frozen synthetic cases")
        if action in ("check", "activate"):
            sp.add_argument("--reviewed", required=True, help="full reviewed candidate commit ID")
    run = sub.add_parser("run", help="run the active revision with one JSON input")
    run.add_argument("name")
    run.add_argument("--input", required=True, help="the JSON value itself, not a file path")

    def invoke(args):
        try:
            out = _dispatch(args)
        except KeyError as e:
            out = {"error": f"unknown tool or change: {e.args[0]}"}
        except (ValueError, OSError, subprocess.TimeoutExpired) as e:
            out = {"error": str(e)}
        print(json.dumps({k: v for k, v in out.items() if k != "extra"}, ensure_ascii=False))
        return int("error" in out or (args.action == "check" and out["state"] != "verified"))
    p.set_defaults(func=invoke)
