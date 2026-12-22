"""Subcommand registrations: doctor, routes, relay, projects, sweep, brief.

Every command reads its configuration from `$PA_CONFIG_DIR` and keeps its state in
`$PA_STATE_DIR` (see paths.py). Nothing is sent to T3 unless the Inbox thread is
recorded in `$PA_CONFIG_DIR/inbox.json`.
"""
import dataclasses
import json
import sys

from .hosts import LOCAL, HostConfigError, get_host, load_hosts
from .registry import command


def _utcnow():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc)


def _config_error(e: Exception) -> int:
    print(f"pa: {e}", file=sys.stderr)
    return 2


@command("doctor")
def _doctor(p):
    from .doctor import FEATURES
    p.add_argument("host", nargs="?", default=LOCAL,
                   help="a host from $PA_CONFIG_DIR/hosts.json (default: local)")
    p.add_argument("--require", action="append", default=[], choices=sorted(FEATURES),
                   help="report this T3 feature as a problem when off or unknown; repeatable")
    p.add_argument("--json", action="store_true")

    def run_doctor(args):
        from .doctor import collect, evaluate
        try:
            host = get_host(args.host)
        except HostConfigError as e:
            return _config_error(e)
        report = evaluate(collect(host), host.environment_id, tuple(args.require))
        if args.json:
            print(json.dumps(dataclasses.asdict(report), indent=1))
        else:
            state = {True: "on", False: "off", None: "unknown"}
            print(f"{report.host}: server {report.server_version} cli {report.t3_version} "
                  f"workflows={state[report.workflows_enabled]} "
                  f"linkedEnvironments={state[report.linked_environments_enabled]} "
                  f"threadImport={report.thread_import} problems={report.problems or 'none'}")
        return 1 if report.problems else 0
    p.set_defaults(func=run_doctor)


@command("routes")
def _routes(p):
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("show", "check"):
        sub.add_parser(name)
    s = sub.add_parser("set")
    s.add_argument("role")
    s.add_argument("--host", required=True)
    s.add_argument("--instance", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--option", action="append", default=[], help="key=value, repeatable")
    s.add_argument("--cap", action="append", default=[], help="key=number, repeatable")
    p.add_argument("--registry", default=None, help="default: $PA_CONFIG_DIR/routes.json")
    p.add_argument("--log", default=None, help="change log; default: $PA_STATE_DIR/routes.log.jsonl")

    def run_routes(args):
        import datetime
        from pathlib import Path

        from . import paths, routes
        from .doctor import collect, evaluate
        path = Path(args.registry) if args.registry else paths.routes_file()
        registry = routes.load(path)
        if args.action == "show":
            print(json.dumps(registry, indent=2, sort_keys=True))
            return 0
        try:
            hosts = load_hosts()
        except HostConfigError as e:
            return _config_error(e)
        wanted = {r["host"] for r in registry.get("roles", {}).values()}
        if args.action == "set":
            wanted.add(args.host)
        instances = {}
        for name in sorted(wanted):
            if name in hosts:
                instances[name] = evaluate(collect(hosts[name]), None).provider_instances
        if args.action == "check":
            problems = routes.validate(registry, instances)
            print("\n".join(problems) or "ok")
            return 1 if problems else 0
        route = {"host": args.host, "instanceId": args.instance, "model": args.model,
                 "options": dict(o.split("=", 1) for o in args.option),
                 "caps": {k: float(v) if "." in v else int(v)
                          for k, v in (c.split("=", 1) for c in args.cap)}}
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            routes.set_role(path, args.role, route, instances_by_host=instances,
                            log_path=Path(args.log) if args.log else paths.routes_log(), now=now)
        except ValueError as e:
            print(f"refused: {e}")
            return 1
        print(f"{args.role} -> {args.host}/{args.instance}/{args.model}")
        return 0
    p.set_defaults(func=run_routes)


@command("relay")
def _relay(p):
    p.add_argument("--state-dir", default=None, help="default: $PA_STATE_DIR")
    p.add_argument("--base-dir", default=None, help="T3 data directory passed to the t3 CLI")
    sub = p.add_subparsers(dest="action", required=True)
    pr = sub.add_parser("present")
    src = pr.add_mutually_exclusive_group(required=True)
    src.add_argument("--record", help="the PA-CHECKPOINT v1 JSON record")
    src.add_argument("--record-file")
    an = sub.add_parser("answer")
    an.add_argument("--run", required=True, help="runId of the question the user answered")
    an.add_argument("--wait", required=True, help="wait of that question")
    an.add_argument("--version", type=int, required=True, help="version of that question")
    an.add_argument("--choice", required=True)
    an.add_argument("--reason", default="")
    an.add_argument("--created-by", required=True, help="createdBy of the user's message")
    an.add_argument("--creation-source", required=True, help="creationSource of the user's message")
    sub.add_parser("status")
    sub.add_parser("reconcile")
    cd = sub.add_parser("cards", help="send confirmation cards and relay their answers")
    cd.add_argument("--quiet-idle", action="store_true", help="print nothing when no card is open")
    for sp in (pr, an, cd, sub.choices["status"], sub.choices["reconcile"]):
        sp.add_argument("--json", action="store_true", help="accepted for symmetry; output is always JSON")

    def run(args):
        from pathlib import Path
        from . import cards, paths, relay
        from .t3cli import Client, T3CliError, thread_send
        ledger = relay.Ledger(Path(args.state_dir) if args.state_dir else paths.state_dir())
        cli = Client(args.base_dir)
        now = _utcnow()
        inbox = paths.inbox()
        # Cards report each tap to the Inbox, so they stay off until the Inbox is recorded.
        card_conf = paths.cards() if inbox else None
        if card_conf:
            ledger.card_link = paths.card_link(card_conf)

        def card_tick():
            if not card_conf:
                return {"status": "disabled"}
            try:
                return cards.tick(
                    ledger, cli, card_thread=card_conf["threadId"], now=now,
                    show=cli.thread_messages,
                    send=lambda thread, text: thread_send(thread, text, base_dir=args.base_dir),
                    notify=lambda text: thread_send(inbox["threadId"], text, base_dir=args.base_dir))
            except T3CliError as e:
                return {"status": "error", "error": str(e)}

        if args.action == "present":
            text = args.record if args.record is not None else Path(args.record_file).read_text()
            text = text.split("PA-CHECKPOINT v1", 1)[-1].strip().strip("`").strip()
            if text.startswith("json"):
                text = text[4:].strip()
            try:
                out = relay.present(ledger, json.loads(text), now=now)
            except (ValueError, json.JSONDecodeError) as e:
                out = {"status": "invalid_record", "error": str(e)}
            if out["status"] == "presented":
                out["card"] = card_tick()
        elif args.action == "answer":
            if args.creation_source == relay.CARD_SOURCE:
                # Card answers come only from `pa relay cards`, never from an agent's report.
                out = {"status": "not_human", "createdBy": args.created_by,
                       "creationSource": args.creation_source}
            else:
                out = relay.answer(ledger, cli, choice=args.choice, reason=args.reason,
                                   created_by=args.created_by, creation_source=args.creation_source,
                                   now=now, run_id=args.run, wait=args.wait, version=args.version)
        elif args.action == "reconcile":
            try:
                out = {"settled": relay.reconcile(ledger, cli, now=now)}
            except T3CliError as e:
                out = {"status": "error", "error": str(e)}
        elif args.action == "cards":
            if card_conf and not cards.needs_tick(ledger, now=now):
                out = {"status": "idle"}
            else:
                out = card_tick()
            if args.quiet_idle and out.get("status") in ("idle", "disabled", "busy"):
                return 0
        else:
            out = relay.status(ledger)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 1 if out.get("status") in ("error", "invalid_record") else 0
    p.set_defaults(func=run)


@command("projects")
def _projects(p):
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("set", help="cache the project list from t3_project_list output")
    s.add_argument("--file", required=True, help="JSON: t3_project_list's {projects: [...]} or a list")
    sub.add_parser("show")

    def run(args):
        from pathlib import Path
        from . import paths
        if args.action == "show":
            print(json.dumps(paths.projects(), indent=1))
            return 0
        data = json.loads(Path(args.file).read_text())
        items = data["projects"] if isinstance(data, dict) else data
        kept = [{"id": x["id"], "title": x.get("title"), "workspaceRoot": x.get("workspaceRoot")}
                for x in items if not x.get("archivedAt") and not x.get("deletedAt")]
        if not kept:
            print(json.dumps({"status": "refused", "error": "no projects in input"}))
            return 1
        paths.write_atomic(paths.config_dir() / "projects.json", json.dumps(kept, indent=1))
        print(json.dumps({"status": "saved", "projects": len(kept)}))
        return 0
    p.set_defaults(func=run)


@command("sweep")
def _sweep(p):
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-alert", action="store_true", help="report only; send nothing to the Inbox")
    p.add_argument("--threads-every", type=int, default=3, help="list project threads every N sweeps")
    p.add_argument("--host", default=LOCAL, help="the host whose T3 this sweep checks (default: local)")
    p.add_argument("--state-dir", default=None, help="default: $PA_STATE_DIR")
    p.add_argument("--base-dir", default=None, help="T3 data directory passed to the t3 CLI")

    def run(args):
        import datetime
        from pathlib import Path
        from . import paths, relay, sweep
        from .doctor import collect, evaluate
        from .t3cli import Client, thread_send
        try:
            host = get_host(args.host)
        except HostConfigError as e:
            return _config_error(e)
        if args.base_dir:
            host = dataclasses.replace(host, t3_home=args.base_dir)
        state_dir = Path(args.state_dir) if args.state_dir else paths.state_dir()
        cli = Client(args.base_dir)
        inbox = paths.inbox()

        def doctor():
            report = evaluate(collect(host), host.environment_id)
            return {"host": host.name, "problems": report.problems,
                    "serverVersion": report.server_version, "environmentId": report.environment_id,
                    "workflowsEnabled": report.workflows_enabled}

        def send(text):
            return thread_send(inbox["threadId"], text, base_dir=args.base_dir)

        def reconcile():
            return relay.reconcile(relay.Ledger(state_dir), cli, now=_utcnow())

        # Without a recorded Inbox thread the sweep only reports.
        out = sweep.run_once(cli, state_dir=state_dir, config_dir=paths.config_dir(),
                             now=datetime.datetime.now().astimezone(), alerts=not args.no_alert,
                             threads_every=args.threads_every, doctor=doctor,
                             send=send if inbox else None, reconcile=reconcile)
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            print(f"swept {out['sweptAt']}: {len(out['findings'])} findings, {out['high']} high")
            for f in out["findings"]:
                print(f"  [{f['severity']}] {f['id']}: {f['summary']}")
        return 0
    p.set_defaults(func=run)


@command("brief")
def _brief(p):
    p.add_argument("--json", action="store_true")
    p.add_argument("--due", default=None, help="HH:MM of the scheduled run this brief fulfils")
    p.add_argument("--state-dir", default=None, help="default: $PA_STATE_DIR")
    p.add_argument("--base-dir", default=None, help="T3 data directory passed to the t3 CLI")

    def run(args):
        import datetime
        from pathlib import Path
        from . import brief, improve, paths, relay
        from .t3cli import Client, T3CliError
        now = datetime.datetime.now().astimezone()
        state_dir = Path(args.state_dir) if args.state_dir else paths.state_dir()
        cli = Client(args.base_dir)
        errors = {}
        projects = paths.projects()
        if projects is None:
            errors["projects"] = "no projects.json; run `pa projects set`"
        threads = {}
        for proj in projects or []:
            try:
                threads[proj["id"]] = cli.threads(proj["id"])
            except T3CliError as e:
                errors[f"thread-list:{proj.get('title') or proj['id']}"] = str(e)[:300]
        latest = state_dir / "sweep" / "latest.json"
        sweep_latest = json.loads(latest.read_text()) if latest.exists() else None
        seen = ((sweep_latest or {}).pop("raw", None) or {}).get("doctor") or {}
        runs = []
        # Workflows are optional: skip them when the last sweep found them turned off.
        if seen.get("workflowsEnabled") is not False:
            try:
                runs = cli.list()
            except T3CliError as e:
                errors["workflow-list"] = str(e)[:300]
        b = brief.build(sweep_latest, threads, projects or [], runs,
                        relay.status(relay.Ledger(state_dir))["open"], now=now)
        try:
            if proposal := improve.suggestion(state_dir):
                b["improvement"] = proposal
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            errors["improvement"] = "Could not read the private improvement history"
        b["health"] += [{"id": f"brief-input-failed:{k}", "severity": "medium", "summary": f"{k}: {v}"}
                        for k, v in sorted(errors.items())]
        path = state_dir / "brief" / f"brief-{now.strftime('%Y%m%d-%H%M')}.html"
        paths.write_atomic(path, brief.render_html(b))
        b["html"] = str(path)
        if args.due:
            b["receipt"] = brief.receipt(state_dir, args.due, now=now)
        if args.json:
            print(json.dumps(b, ensure_ascii=False, indent=1))
        else:
            t = b["threads"]
            print(f"brief {b['window']['to']}: completed {t['completed']}, failed {len(t['failed'])}, "
                  f"decisions {len(b['decisions'])}, health {len(b['health'])}; html {b['html']}")
        return 0
    p.set_defaults(func=run)
