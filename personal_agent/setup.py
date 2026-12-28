"""`pa init`: set up the Inbox workspace, its T3 project and thread, and the optional modules.

Every step is idempotent, and `--dry-run` prints the plan without changing anything:

1. Create the profile from the packaged example when it is missing, then stop so
   the owner can review it (`--yes` continues with the example's values).
2. Create the Inbox workspace as a git repository with a local identity; render
   the rules (AGENTS.md and CLAUDE.md), .claude/settings.json and the hooks;
   create missing memory files and move the old Open tasks section to
   private/tasks.md; commit. Uncommitted edits to the rendered files are
   committed first, so nothing is lost when they are replaced.
3. Register the workspace as a T3 project (`t3 project add`; an existing
   project is accepted).
4. Unless inbox.json already points at an existing thread of this workspace, or
   `--no-thread`: start the Inbox thread with a welcome message and record
   {projectId, threadId, workspaceRoot} in $PA_CONFIG_DIR/inbox.json.
5. [modules] cards: the card thread's own workspace, project and thread
   (cards.json) and its LaunchAgent. [modules] sweep: the sweep LaunchAgent.
   A module switched off has its LaunchAgent unloaded and removed.

`--update` re-renders the rules, settings and hooks and migrates open tasks.

Templates use `{{key.path}}` substitution and `<!-- if key.path -->` /
`<!-- if not key.path -->` ... `<!-- end -->` blocks, which may nest.
"""
import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from . import plugins
from . import profile as profiles
from .paths import config_dir, read_json, state_dir, write_atomic
from .registry import command

PACKAGE = Path(__file__).resolve().parent
TEMPLATES = profiles.TEMPLATES
# LaunchAgent templates: inside the package when a build bundles them there,
# else host/macos/ of the source checkout.
LAUNCHD_TEMPLATE_DIRS = (PACKAGE / "host" / "macos", PACKAGE.parent / "host" / "macos")
LAUNCHCTL = "/bin/launchctl"
IS_MACOS = sys.platform == "darwin"
GIT_NAME, GIT_EMAIL = "Personal Agent", "pa@localhost"
HOOKS = ("memory-snapshot.sh", "post-compact.sh", "pa_role.py", "reply-guard.py", "memory-cap.py")
REPLY_GUARD = ".claude/hooks/reply-guard.py"
JOBS = ("sweep", "cards")
CARDS_HELLO = "Say in one line what this thread is for."


class SetupError(RuntimeError):
    pass


class TemplateError(SetupError):
    pass


# --- templates ---------------------------------------------------------------

_DIRECTIVE = re.compile(
    r"^[ \t]*<!-- (?P<line>if (?:not )?[\w.]+|end) -->[ \t]*\n"
    r"|<!-- (?P<inline>if (?:not )?[\w.]+|end) -->", re.M)
_VAR = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def lookup(ctx: dict, key: str):
    value = ctx
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            raise TemplateError(f"unknown template key {key!r}")
        value = value[part]
    return value


def render(text: str, ctx: dict, escape=None) -> str:
    """Resolve `<!-- if -->` blocks, then substitute `{{key.path}}` (escaped with
    `escape` when given). A directive alone on its line takes the line with it."""
    out, shown, pos = [], [], 0
    for m in _DIRECTIVE.finditer(text):
        if all(shown):
            out.append(text[pos:m.start()])
        pos = m.end()
        directive = m.group("line") or m.group("inline")
        if directive == "end":
            if not shown:
                raise TemplateError("<!-- end --> without <!-- if -->")
            shown.pop()
            continue
        cond = directive[3:]
        negate = cond.startswith("not ")
        shown.append(bool(lookup(ctx, cond[4:] if negate else cond)) != negate)
    if shown:
        raise TemplateError("<!-- if --> without <!-- end -->")
    out.append(text[pos:])

    def value(m: re.Match) -> str:
        v = lookup(ctx, m.group(1))
        if isinstance(v, bool):
            v = "true" if v else "false"
        elif isinstance(v, (dict, list)):
            raise TemplateError(f"template key {m.group(1)!r} is not a scalar")
        v = str(v)
        return escape(v) if escape else v

    return _VAR.sub(value, "".join(out))


def _squeeze(text: str) -> str:
    """Markdown output: at most one blank line in a row, one final newline."""
    return re.sub(r"\n{3,}", "\n\n", text).rstrip("\n") + "\n"


def _template(name: str) -> str:
    return (TEMPLATES / name).read_text()


def _target(model: dict) -> dict:
    """A `delegate_task` target for a [models.*] table."""
    target = {}
    if model["provider"]:
        target = {"providerInstanceId": model["provider"], "model": model["model"]}
        if model["effort"]:
            target["options"] = {profiles.effort_option(model["provider"]): model["effort"]}
    return target


def context(prof: dict) -> dict:
    """The profile plus derived values under `render.*`."""
    script = profiles.script_for(prof["agent"]["language"])
    level = prof["autonomy"]["level"]
    notes = [n.strip().replace("\n", "\n  ") for n in prof["autonomy"]["notes"]]
    return {**prof, "render": {
        "worker_target": json.dumps(_target(prof["models"]["worker"]), ensure_ascii=False),
        "ask": level == "ask",
        "trusted": level == "trusted",
        "notes": "\n".join(f"- {n}" for n in notes),
        "script": script[0] if script else "",
        # Python literals for the reply guard.
        "py_language": json.dumps(prof["agent"]["language"]),
        "py_script": json.dumps(script[1]) if script else "None",
        "py_state_dir": json.dumps(str(state_dir().absolute())),
        "py_inbox": json.dumps(str((config_dir() / "inbox.json").absolute())),
    }}


def inbox_rules(ctx: dict) -> str:
    return _squeeze(render(_template("inbox-rules.md"), ctx))


def rules_files(ctx: dict) -> dict:
    """The full rules in the file that the front model's harness reads, and only the worker
    rules in the other one. A provider that is neither Claude Code nor Codex can read either
    file, so both then hold the full rules."""
    full = inbox_rules(ctx)
    files = {"AGENTS.md": full, "CLAUDE.md": full}
    front = ctx["models"]["front"]["provider"]
    for harness, main, other in (("claude", "CLAUDE.md", "AGENTS.md"), ("codex", "AGENTS.md", "CLAUDE.md")):
        if front.startswith(harness):
            intro = render(_template("worker-rules.md"), {**ctx, "full_rules": main})
            files[other] = _squeeze(intro + full[full.rindex("\n## Worker\n"):])
    return files


def cards_rules(ctx: dict) -> str:
    return _squeeze(render(_template("cards-rules.md"), ctx))


def welcome_message(ctx: dict) -> str:
    return render(_template("welcome.md"), ctx).strip() + "\n"


def _subst_json(node, ctx: dict):
    if isinstance(node, str):
        return render(node, ctx)
    if isinstance(node, list):
        return [_subst_json(n, ctx) for n in node]
    if isinstance(node, dict):
        return {k: _subst_json(v, ctx) for k, v in node.items()}
    return node


def _is_ours(hook) -> bool:
    cmd = hook.get("command", "") if isinstance(hook, dict) else ""
    return any(f'"$CLAUDE_PROJECT_DIR/.claude/hooks/{name}"' in cmd for name in HOOKS)


def _strip_ours(entries) -> list:
    kept = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
            kept.append(entry)
            continue
        inner = [h for h in entry["hooks"] if not _is_ours(h)]
        if inner:
            kept.append({**entry, "hooks": inner})
    return kept


def merge_settings(existing: dict, ours: dict) -> dict:
    """Our keys replace the same keys; every other key and every hook that is not one of
    ours stays as the owner left it."""
    out = dict(existing)
    for key, value in ours.items():
        if key != "hooks":
            out[key] = value
    old_hooks = existing.get("hooks") or {}
    if not isinstance(old_hooks, dict):
        raise SetupError("`hooks` in .claude/settings.json is not an object; fix it and retry")
    hooks = {}
    for event, entries in old_hooks.items():
        kept = _strip_ours(entries)
        if kept:
            hooks[event] = kept
    for event, entries in ours.get("hooks", {}).items():
        hooks.setdefault(event, []).extend(entries)
    out["hooks"] = hooks
    return out


def claude_settings(ctx: dict, existing_text: str | None) -> str:
    ours = _subst_json(json.loads(_template("claude-settings.json")), ctx)
    if not ctx["render"]["script"]:
        # Latin-script language: the reply guard has nothing to check.
        ours["hooks"]["Stop"] = [{**e, "hooks": [h for h in e["hooks"]
                                                 if REPLY_GUARD not in h.get("command", "")]}
                                 for e in ours["hooks"]["Stop"]]
    existing = {}
    if existing_text and existing_text.strip():
        try:
            existing = json.loads(existing_text)
        except ValueError as e:
            raise SetupError(f".claude/settings.json is not valid JSON ({e}); fix or remove it") from None
        if not isinstance(existing, dict):
            raise SetupError(".claude/settings.json is not a JSON object; fix or remove it")
    return json.dumps(merge_settings(existing, ours), indent=2, ensure_ascii=False) + "\n"


# --- output ------------------------------------------------------------------

class Out:
    def __init__(self, dry: bool):
        self.dry = dry

    def step(self, verb: str, detail: str = "") -> None:
        print(f"  {'would ' if self.dry else ''}{verb} {detail}".rstrip())


def _tail(text: str, n: int = 400) -> str:
    text = text.strip()
    return text if len(text) <= n else "..." + text[-n:]


# --- git workspace -----------------------------------------------------------

def _git(ws: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        p = subprocess.run(["git", "-C", str(ws), *args], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    except OSError as e:
        raise SetupError(f"cannot run git: {e.strerror or e}") from None
    if check and p.returncode != 0:
        raise SetupError(f"git {' '.join(args[:2])} in {ws}: {_tail(p.stderr or p.stdout)}")
    return p


def _commit(ws: Path, paths: list[str], message: str) -> bool:
    """Commit the given paths (only those) if they differ from HEAD; True if committed."""
    present = [p for p in paths if (ws / p).exists()]
    if not present:
        return False
    _git(ws, "add", "--", *present)
    if _git(ws, "diff", "--cached", "--quiet", "--", *present, check=False).returncode == 0:
        return False
    _git(ws, "commit", "-q", "-m", message, "--", *present)
    return True


def _init_tasks(ws: Path, out: Out, create_only: dict) -> list[str]:
    """Create the list once. Handle legacy MEMORY.md here, not in the create-only pass."""
    memory, tasks = ws / "MEMORY.md", ws / "private/tasks.md"
    original = memory.read_bytes() if memory.exists() else b""
    headings = list(re.finditer(rb"^[ \t]*#+[ \t]*Open[ \t]+tasks\b.*", original, re.M | re.I))
    if headings:
        create_only.pop("MEMORY.md", None)
    if tasks.exists() or tasks.is_symlink():
        if headings:
            out.step("skip", "both Open tasks in MEMORY.md and private/tasks.md exist; kept both")
        return []

    content = _template("tasks.md").encode()
    if headings:
        heading = headings[0]
        start = heading.start()
        following = re.compile(rb"^ {0,3}#{1,2}(?:[ \t]|\r?$)", re.M).search(original, heading.end())
        end = following.start() if following else len(original)
        before, content = original[:start], original[start:end]
        fences = re.findall(rb"^ {0,3}(`{3,}|~{3,})", before, re.M)
        # Code, comments and underlined headings make the end of the section uncertain.
        if (len(headings) != 1 or heading.group().rstrip() != b"## Open tasks" or memory.is_symlink()
                or len(fences) % 2 or len(set(fences)) > 1 or before.count(b"<!--") != before.count(b"-->")
                or re.search(rb"^ {0,3}(?:```|~~~|(?:-{2,}|={2,})[ \t]*\r?$)|<!--|-->", content, re.M)):
            out.step("skip", "ambiguous Open tasks section in MEMORY.md; left memory unchanged")
            return []
    if out.dry:
        out.step(*(("move", "## Open tasks from MEMORY.md to private/tasks.md") if headings
                   else ("create", str(tasks))))
        return []

    if headings:
        _commit(ws, ["MEMORY.md"], "Keep memory before moving open tasks")
    tasks.parent.mkdir(exist_ok=True)
    try:
        with tasks.open("xb") as f:
            f.write(content)
    except FileExistsError:
        out.step("skip", "private/tasks.md appeared during setup; kept both files")
        return []
    # An ignored or linked folder has no history. Find out before touching MEMORY.md.
    if _git(ws, "add", "--", "private/tasks.md", check=False).returncode:
        tasks.unlink()
        out.step("skip", "git cannot track private/tasks.md; left memory unchanged")
        return []
    if not headings:
        out.step("create", str(tasks))
        return ["private/tasks.md"]

    # Prepare the replacement before the final read: the Inbox may still be editing memory.
    with tempfile.TemporaryDirectory(dir=ws) as tmp:
        replacement = Path(tmp) / "MEMORY.md"
        replacement.write_bytes(original[:start] + original[end:])
        replacement.chmod(memory.stat().st_mode & 0o777)
        if memory.read_bytes() != original or tasks.read_bytes() != content:
            out.step("skip", "MEMORY.md changed during setup; kept both files")
            return ["private/tasks.md"]
        replacement.replace(memory)
    out.step("move", "## Open tasks from MEMORY.md to private/tasks.md")
    return ["MEMORY.md", "private/tasks.md"]


def sync_workspace(ws: Path, managed: dict, create_only: dict, out: Out, message: str,
                   *, migrate_tasks: bool = False) -> None:
    """Make `ws` a git repository holding `managed` files (rewritten when they differ) and
    `create_only` files (written only when absent), then commit them.

    Both map a path relative to `ws` to (text, mode or None)."""
    new_repo = not (ws / ".git").exists()
    if not ws.exists():
        out.step("create", f"{ws}/")
        if not out.dry:
            ws.mkdir(parents=True)
    if new_repo:
        out.step("run", f"git init {ws}")
        if not out.dry:
            _git(ws, "init", "-q")
    if out.dry and new_repo:
        out.step("set", f"git identity {GIT_NAME} <{GIT_EMAIL}> in {ws}")
    elif _git(ws, "config", "--local", "--get", "user.email", check=False).returncode != 0:
        out.step("set", f"git identity {GIT_NAME} <{GIT_EMAIL}> in {ws}")
        if not out.dry:
            _git(ws, "config", "--local", "user.name", GIT_NAME)
            _git(ws, "config", "--local", "user.email", GIT_EMAIL)

    # Keep the owner's own version of a generated file in history before replacing it.
    names = list(managed)
    if out.dry and new_repo:
        dirty = any((ws / n).exists() for n in names)
    else:
        dirty = bool(_git(ws, "status", "--porcelain", "--", *names, check=False).stdout.strip())
    if dirty:
        out.step("commit", "local versions of the generated files before replacing them")
        if not out.dry:
            _commit(ws, names, "Keep local edits before pa init re-renders them")

    if migrate_tasks:
        try:
            names.extend(_init_tasks(ws, out, create_only))
        except OSError as e:
            raise SetupError(f"cannot set up open tasks: {e}") from None

    for rel, (text, mode) in (managed | create_only).items():
        path = ws / rel
        if path.exists():
            if rel in create_only:
                out.step("keep", f"{path} (never overwritten)")
                continue
            if path.read_text() == text and (mode is None or path.stat().st_mode & 0o777 == mode):
                continue
            out.step("update", str(path))
        else:
            out.step("create", str(path))
        if not out.dry:
            write_atomic(path, text, mode)

    if out.dry:
        out.step("commit", f"the changes in {ws}")
    elif _commit(ws, names + list(create_only), message):
        out.step("commit", f"\"{message}\" in {ws}")


def inbox_files(ws: Path, ctx: dict) -> dict:
    settings_path = ws / ".claude" / "settings.json"
    existing = settings_path.read_text() if settings_path.exists() else None
    files = {**{name: (rules, None) for name, rules in rules_files(ctx).items()},
             ".claude/settings.json": (claude_settings(ctx, existing), None)}
    for name in HOOKS:
        files[f".claude/hooks/{name}"] = (render(_template(f"hooks/{name}"), ctx), 0o755)
    return files


def memory_files() -> dict:
    return {"MEMORY.md": (_template("MEMORY.md"), None),
            "knowledge/README.md": (_template("knowledge-README.md"), None)}


# --- T3 ----------------------------------------------------------------------

def _t3(prof: dict, cmd: list[str], rest: list[str], timeout: float = 180) -> subprocess.CompletedProcess:
    argv = [profiles.t3_bin(prof), *cmd]
    if prof["t3"]["base_dir"]:
        argv += ["--base-dir", prof["t3"]["base_dir"]]
    argv += rest
    try:
        return subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SetupError(f"t3 {' '.join(cmd)} timed out after {timeout:.0f}s") from None
    except OSError as e:
        raise SetupError(f"cannot run {argv[0]}: {e.strerror or e}. Install T3 Code, or set "
                         "[t3] bin in the profile or T3_BIN") from None


def project_add(prof: dict, ws: Path, out: Out) -> None:
    out.step("run", f"t3 project add {ws}")
    if out.dry:
        return
    p = _t3(prof, ["project", "add"], [str(ws)])
    text = (p.stdout + "\n" + p.stderr).strip()
    # T3 refuses a folder that is already a project; that is the state we want.
    if p.returncode != 0 and "already" not in text.lower():
        raise SetupError(f"t3 project add {ws}: {_tail(text)}")


def _thread_exists(prof: dict, thread_id: str) -> bool:
    p = _t3(prof, ["thread", "show"], ["--messages", "0", "--json", thread_id], timeout=60)
    if p.returncode == 0:
        return True
    text = (p.stderr or p.stdout).strip()
    # Only a known missing thread permits creating another Inbox.
    if text == "The thread was not found." or text.startswith(f"Thread {thread_id} is no longer available."):
        return False
    raise SetupError(f"t3 thread show: {_tail(text)}")


def _parse_json_output(stdout: str) -> dict:
    for candidate in (stdout, *reversed(stdout.strip().splitlines())):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    raise SetupError(f"t3 thread start printed no JSON: {_tail(stdout)}")


def _model_args(model: dict) -> list[str]:
    if not model["provider"]:
        return []
    args = ["--provider", model["provider"], "--model", model["model"]]
    if model["effort"]:
        args += ["--option", f"{profiles.effort_option(model['provider'])}={model['effort']}"]
    return args


def ensure_thread(prof: dict, out: Out, *, ws: Path, title: str, message: str, model: dict,
                  record: Path, no_thread: bool, extra: dict | None = None) -> dict | None:
    """The recorded thread of `ws` if it still exists, else a new one (recorded in `record`).
    In a dry run, a thread that would be started is returned as {"threadId": None}."""
    try:
        known = read_json(record)
    except ValueError as e:
        raise SetupError(f"{record} is not valid JSON ({e}); fix or remove it") from None
    if known and (not known.get("threadId") or known.get("workspaceRoot") != str(ws)):
        known = None
    if no_thread:
        out.step("skip", f"starting \"{title}\" (--no-thread)")
        return known
    if known:
        if out.dry:
            out.step("check", f"that thread {known['threadId']} ({record.name}) still exists, "
                              "else start a new one")
            return known
        if _thread_exists(prof, known["threadId"]):
            out.step("keep", f"thread {known['threadId']} ({record.name})")
            # Fill in values that were not known when the record was written.
            missing = {k: v for k, v in (extra or {}).items() if v is not None and not known.get(k)}
            if missing:
                known = {**known, **missing}
                write_atomic(record, json.dumps(known, indent=2) + "\n")
                out.step("update", f"{record} ({', '.join(missing)})")
            return known
        out.step("note", f"thread {known['threadId']} from {record.name} no longer exists")
    rest = ["--json", "--title", title, *_model_args(model), str(ws), message]
    shown = [*rest[:-1], "<welcome message>" if message.startswith("PA-SETUP") else message]
    out.step("run", "t3 thread start " + shlex.join(shown))
    if out.dry:
        out.step("write", str(record))
        return {"threadId": None}
    p = _t3(prof, ["thread", "start"], rest)
    if p.returncode != 0:
        raise SetupError(f"t3 thread start: {_tail(p.stderr or p.stdout)}")
    data = _parse_json_output(p.stdout)
    if not data.get("threadId") or not data.get("projectId"):
        raise SetupError(f"t3 thread start printed no threadId/projectId: {_tail(p.stdout)}")
    entry = {"projectId": data["projectId"], "threadId": data["threadId"], "workspaceRoot": str(ws),
             **(extra or {})}
    write_atomic(record, json.dumps(entry, indent=2) + "\n")
    out.step("write", f"{record} (thread {data['threadId']})")
    return entry


def environment_id(prof: dict) -> str | None:
    """This T3 server's environment id, from `<T3 home>/userdata/environment-id`."""
    try:
        return (profiles.t3_home(prof) / "userdata" / "environment-id").read_text().strip() or None
    except OSError:
        return None


# --- LaunchAgents ------------------------------------------------------------

def _pa_program() -> str:
    argv0 = Path(sys.argv[0])
    if argv0.name == "pa" and argv0.exists():
        return os.path.abspath(argv0)
    found = shutil.which("pa")
    if found:
        return os.path.abspath(found)
    raise SetupError("cannot find the `pa` command for the LaunchAgent; install it "
                     "(for example `uv tool install .` in the add-on checkout) and run `pa init` again")


def _absolute_bin(path: str) -> str:
    if os.sep not in path:
        return shutil.which(path) or path
    return os.path.abspath(path)


def _launchd_template(job: str) -> str:
    for d in LAUNCHD_TEMPLATE_DIRS:
        if (d / f"{job}.plist.in").exists():
            return (d / f"{job}.plist.in").read_text()
    raise SetupError(f"LaunchAgent template {job}.plist.in not found; run `pa` from the add-on's "
                     "source checkout (host/macos/)")


def launchd_context(prof: dict, label: str) -> dict:
    pa = _pa_program()
    t3 = _absolute_bin(profiles.t3_bin(prof))
    home = str(Path.home())
    dirs = [os.path.dirname(pa), os.path.dirname(t3), f"{home}/.local/bin", "/opt/homebrew/bin",
            "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    path = ":".join(dict.fromkeys(d for d in dirs if d))
    return {"label": label, "pa": pa, "home": home, "path": path,
            "config_dir": str(config_dir().absolute()), "state_dir": str(state_dir().absolute()),
            "t3_bin": t3, "t3_home": prof["t3"]["base_dir"] or os.environ.get("T3CODE_HOME", ""),
            "log_dir": str((state_dir() / "logs").absolute())}


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([LAUNCHCTL, *args], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)


def launch_agents(prof: dict, out: Out, ready: dict) -> None:
    """Load the LaunchAgent of each enabled module whose thread is recorded (`ready`), and
    unload and remove the LaunchAgent of each disabled one."""
    prefix = prof["services"]["label_prefix"]
    agents = Path.home() / "Library" / "LaunchAgents"
    domain = f"gui/{os.getuid()}"
    for job in JOBS:
        label = f"{prefix}.{job}"
        plist = agents / f"{label}.plist"
        if not prof["modules"][job]:
            if plist.exists():
                out.step("unload", f"{label} and remove {plist} ([modules] {job} = false)")
                if not out.dry and IS_MACOS:
                    _launchctl("bootout", f"{domain}/{label}")
                if not out.dry:
                    plist.unlink()
            continue
        if not IS_MACOS:
            out.step("skip", f"{label}: LaunchAgents need macOS")
            continue
        if not ready[job]:
            thread = "Inbox" if job == "sweep" else "card"
            out.step("skip", f"{label}: no {thread} thread is recorded yet")
            continue
        text = render(_launchd_template(job), launchd_context(prof, label), escape=xml_escape)
        try:
            plistlib.loads(text.encode())
        except Exception as e:  # a malformed render must never reach launchd
            raise SetupError(f"rendered {label}.plist is not a valid plist: {e}") from None
        changed = not plist.exists() or plist.read_text() != text
        if changed:
            out.step("write", str(plist))
        if out.dry:
            out.step("load" if changed else "check that it is loaded:", label)
            continue
        if changed:
            (state_dir() / "logs").mkdir(parents=True, exist_ok=True)
            write_atomic(plist, text)
        if changed or _launchctl("print", f"{domain}/{label}").returncode != 0:
            _launchctl("bootout", f"{domain}/{label}")
            p = _launchctl("bootstrap", domain, str(plist))
            if p.returncode != 0:
                raise SetupError(f"launchctl bootstrap {label}: {_tail(p.stderr or p.stdout)}")
            out.step("load", label)
        else:
            out.step("keep", f"{label} (loaded)")


# --- command -----------------------------------------------------------------

@command("init")
def _init(p):
    p.description = "Set up the Inbox workspace, its T3 thread and the optional modules."
    p.add_argument("--profile", metavar="PATH",
                   help="profile to use (default: $PA_CONFIG_DIR/profile.toml)")
    p.add_argument("--dry-run", action="store_true", help="print the plan without changing anything")
    p.add_argument("--update", action="store_true",
                   help="refresh rules, settings and hooks and migrate open tasks without contacting T3")
    p.add_argument("--no-thread", action="store_true", help="do not start the Inbox or card thread")
    p.add_argument("--yes", action="store_true",
                   help="continue with a newly created profile instead of stopping for review")
    p.set_defaults(func=run)


def run(args) -> int:
    out = Out(args.dry_run)
    try:
        return _run(args, out)
    except (SetupError, profiles.ProfileError) as e:
        print(f"pa init: {e}", file=sys.stderr)
        return 1


def _run(args, out: Out) -> int:
    path = Path(args.profile).expanduser() if args.profile else profiles.default_path()
    if out.dry:
        print("pa init --dry-run: nothing is changed. Plan:")
    if path.exists():
        prof = profiles.load(path)
    else:
        if args.update:
            raise SetupError(f"no profile at {path}; run `pa init` first")
        out.step("create", f"{path} (from the example)")
        if not out.dry:
            write_atomic(path, profiles.example_text())
        if not args.yes:
            again = f"pa init --profile {shlex.quote(str(path))}" if args.profile else "pa init"
            print(f"{'Would stop here: review' if out.dry else 'Review'} {path} (name, language, "
                  f"models, autonomy, modules), then run `{again}` again, or pass --yes to "
                  "continue with the example's values.")
            return 0
        prof = profiles.parse(profiles.example_text(), str(path))
    ctx = context(prof)
    name = prof["agent"]["name"]
    ws = Path(prof["workspace"]["inbox"])
    cards_ws = Path(prof["workspace"]["cards"])
    if args.update and not ws.exists():
        raise SetupError(f"no workspace at {ws}; run `pa init` first")

    message = "pa init --update: rules, settings and hooks" if args.update else \
        "pa init: rules, settings and hooks"
    sync_workspace(ws, inbox_files(ws, ctx), {} if args.update else memory_files(), out, message,
                   migrate_tasks=True)
    if not out.dry:
        for problem in plugins.relink(ws):
            out.step("skip", problem)
    if prof["modules"]["cards"] and (not args.update or cards_ws.exists()):
        rules = cards_rules(ctx)
        sync_workspace(cards_ws, {"AGENTS.md": (rules, None), "CLAUDE.md": (rules, None)}, {}, out,
                       message.replace("rules, settings and hooks", "card thread rules"))
    if args.update:
        if not out.dry:
            print("Rules, settings and hooks are up to date. The agent reads the new rules on "
                  "its next turn.")
        return 0

    project_add(prof, ws, out)
    inbox = ensure_thread(prof, out, ws=ws, title=f"{name} Inbox", message=welcome_message(ctx),
                          model=prof["models"]["front"], record=config_dir() / "inbox.json",
                          no_thread=args.no_thread)
    cards = None
    if prof["modules"]["cards"]:
        project_add(prof, cards_ws, out)
        cards = ensure_thread(prof, out, ws=cards_ws, title=f"{name} Cards", message=CARDS_HELLO,
                              model=prof["models"]["worker"], record=config_dir() / "cards.json",
                              no_thread=args.no_thread,
                              extra={"environmentId": environment_id(prof)})
        if cards and cards.get("threadId") and not cards.get("environmentId"):
            print(f"  note: T3's environment id was not found under {profiles.t3_home(prof)}; "
                  "card links stay off until cards.json has one")
    launch_agents(prof, out, {"sweep": inbox is not None, "cards": cards is not None})

    print("Next:" if not out.dry else "Next, after running without --dry-run:")
    if inbox is None:
        print("- Start the Inbox thread: run `pa init` without --no-thread.")
    else:
        print(f"- Open T3 on your phone and pin \"{name} Inbox\". If the phone is not connected "
              "to this Mac yet, run `t3 up`, then `t3 pair` and scan the code.")
    if cards is not None:
        print(f"- Pin \"{name} Cards\" too; decisions appear there as cards.")
    return 0
