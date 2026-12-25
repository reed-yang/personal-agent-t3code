"""`pa plugin`: optional commands and skills that live outside this package.

A plugin is a folder with a `pa-plugin.toml` (docs/plugins.md). It runs as its own process with its
own dependencies, so it cannot break the core. It is not a sandbox: a plugin has the user's permissions.

A plugin from Git is exported at one commit to `$PA_STATE_DIR/plugins/<name>/code/<commit>`, next to the
clone it came from. A plugin in a local folder runs from that folder, so edits take effect at once.
Installing, listing and updating never run plugin code.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from . import paths, profile
from .registry import COMMANDS, command

MANIFEST = "pa-plugin.toml"
NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
GIT_URL = re.compile(r"(https|ssh|file)://\S+|[\w.-]+@[\w.-]+:\S+")
# Where Claude Code and Codex look for the skills of a project.
SKILL_DIRS = (".claude/skills", ".agents/skills")


class PluginError(ValueError):
    pass


def _root() -> Path:
    return paths.state_dir().absolute() / "plugins"


def data_dir(name: str) -> Path:
    """The plugin's own files. They survive updates and removal."""
    return paths.state_dir().absolute() / "plugin-data" / name


def _git(*args, repo: Path | None = None, text: bool = True):
    # The user's own Git configuration applies, so private repositories work.
    p = subprocess.run(["git", *(["-C", str(repo)] if repo else []), *args], capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=120, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if p.returncode:
        raise PluginError(p.stderr.decode(errors="replace").strip()[-400:] or f"git {args[0]} failed")
    return p.stdout.decode() if text else p.stdout


def _manifest(text: str) -> dict:
    try:
        m = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PluginError(f"{MANIFEST}: {e}") from None
    m = {"run": [], "skills": [], "needs": []} | m
    # A key from a later version must not be ignored: the plugin would work only in part.
    if unknown := m.keys() - {"name", "description", "run", "skills", "needs"}:
        raise PluginError(f"{MANIFEST}: unknown key {', '.join(sorted(unknown))}; this plugin may need a newer pa")
    if not NAME.fullmatch(str(m.get("name"))):
        raise PluginError(f"{MANIFEST}: name must be a short lowercase name")
    if not isinstance(m.get("description"), str) or not m["description"].strip():
        raise PluginError(f"{MANIFEST}: description is missing")
    for key in ("run", "skills", "needs"):
        if not isinstance(m[key], list) or not all(isinstance(v, str) and v for v in m[key]):
            raise PluginError(f"{MANIFEST}: {key} must be a list of strings")
    if not m["run"] and not m["skills"]:
        raise PluginError(f"{MANIFEST}: a plugin needs run, skills or both")
    return m


def _read(folder: Path) -> dict:
    try:
        m = _manifest((folder / MANIFEST).read_text())
    except OSError:
        raise PluginError(f"no {MANIFEST} in {folder}") from None
    for skill in m["skills"]:
        path = (folder / skill).resolve()
        if not path.is_relative_to(folder.resolve()) or not (path / "SKILL.md").is_file():
            raise PluginError(f"no SKILL.md in {skill}")
    return m


def names() -> list[str]:
    return sorted(p.parent.name for p in _root().glob("*/plugin.json"))


def _load(name: str) -> tuple[Path, dict]:
    home = _root() / name
    record = paths.read_json(home / "plugin.json") if NAME.fullmatch(name) else None
    if record is None:
        raise PluginError(f"no plugin named {name}; see `pa plugin list`")
    return home, record


def _folder(home: Path, record: dict) -> Path:
    return Path(record["folder"]) if "folder" in record else home / "code" / record["commit"]


def _describe(m: dict, record: dict) -> dict:
    out = {"name": m["name"], "description": m["description"], "needs": m["needs"],
           "skills": [Path(s).name for s in m["skills"]], **record}
    out.pop("links", None)
    return out | ({"command": f"pa {m['name']}"} if m["run"] else {})


def _export(repo: Path, commit: str, path: str, target: Path) -> dict:
    """Write the plugin's files at one commit, without Git metadata, and check its manifest."""
    if not target.exists():
        archive = _git("archive", "--format=tar", f"{commit}:{path}", repo=repo, text=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / "files"
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(staged, filter="data")
            _read(staged)
            staged.rename(target)
    return _read(target)


# --- skills --------------------------------------------------------------------

def _workspace() -> Path | None:
    inbox = paths.read_json(paths.config_dir() / "inbox.json")
    if inbox:
        return Path(inbox["workspaceRoot"])
    if profile.default_path().exists():
        ws = Path(profile.load()["workspace"]["inbox"])
        return ws if ws.is_dir() else None
    return None


def _links(m: dict, folder: Path, ws: Path | None) -> dict[Path, Path]:
    return {ws / base / Path(skill).name: folder / skill
            for skill in m["skills"] for base in SKILL_DIRS} if ws else {}


def _check_links(links, record: dict) -> None:
    for link in links:
        if os.path.lexists(link) and str(link) not in record.get("links", []):
            raise PluginError(f"{link} already exists; remove it or rename the skill")


def _unlink(record: dict) -> None:
    for link in map(Path, record.get("links", [])):
        if link.is_symlink():
            link.unlink()


def _activate(home: Path, old: dict, new: dict, ws: Path | None) -> None:
    """Record the version in use and link its skills into the Inbox workspace, where the front
    model and its background agents start."""
    folder = _folder(home, new)
    links = _links(_read(folder), folder, ws)
    _check_links(links, old)
    new["links"] = [str(link) for link in links]
    paths.write_atomic(home / "plugin.json", json.dumps(new, indent=1) + "\n")
    _unlink(old)
    for link, target in links.items():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)


def relink(ws: Path) -> list[str]:
    """Link every plugin's skills into `ws`; returns the problems. `pa init` calls it, because a
    plugin can be older than the workspace."""
    problems = []
    for name in names():
        try:
            home, record = _load(name)
            _activate(home, record, {k: v for k, v in record.items() if k != "links"}, ws)
        except (ValueError, OSError) as e:
            problems.append(f"plugin {name}: {e}")
    return problems


# --- actions -------------------------------------------------------------------

def _catalog() -> str:
    path = profile.default_path()
    return os.path.expanduser((profile.load(path) if path.exists() else profile.DEFAULTS)["plugins"]["catalog"])


def available() -> list[dict]:
    installed = names()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "catalog.git"
        _git("clone", "-q", "--bare", "--depth", "1", "--", _catalog(), str(repo))
        out = []
        for file in _git("ls-tree", "-r", "--name-only", "HEAD", repo=repo).splitlines():
            name, _, rest = file.partition("/")
            if rest == MANIFEST:
                try:
                    entry = _describe(_manifest(_git("show", f"HEAD:{file}", repo=repo)), {})
                except PluginError as e:
                    entry = {"name": name, "error": str(e)}
                out.append(entry | {"installed": name in installed})
    return out


def add(source: str, path: str = "", ref: str = "", dry: bool = False) -> dict:
    root = _root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".add-") as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        if source.startswith((".", "/", "~")):
            if path or ref:
                raise PluginError("--path and --ref are for Git repositories")
            record = {"folder": str(Path(source).expanduser().resolve())}
            m = _read(Path(record["folder"]))
        else:
            if NAME.fullmatch(source):
                source, path = _catalog(), source
            elif not GIT_URL.fullmatch(source):
                raise PluginError("give a catalog name, a Git URL, or a folder that starts with . / or ~")
            path = path.strip("/")
            repo = home / "repo.git"
            _git("clone", "-q", "--bare", "--", source, str(repo))
            commit = _git("rev-parse", "--verify", f"{ref or 'HEAD'}^{{commit}}", repo=repo).strip()
            if not _git("ls-tree", commit, "--", f"{path}/{MANIFEST}".lstrip("/"), repo=repo):
                raise PluginError(f"no {MANIFEST} in {path or 'the repository'} at {commit[:12]}")
            record = {"source": source, "path": path, "ref": ref, "commit": commit}
            m = _export(repo, commit, path, _folder(home, record))
        name = m["name"]
        if name in COMMANDS:
            raise PluginError(f"`pa {name}` is a core command; a plugin cannot replace it")
        if (root / name).exists():
            raise PluginError(f"{name} is already installed; remove it first, or use `pa plugin update {name}`")
        ws = _workspace()
        _check_links(_links(m, home, ws), {})
        out = _describe(m, record)
        if not dry:
            # Recorded before it is linked, so `remove` works even when linking fails.
            paths.write_atomic(home / "plugin.json", json.dumps(record, indent=1) + "\n")
            home.rename(root / name)
            _activate(root / name, {}, record, ws)
        return out | {"installed": not dry}


def update(name: str, reviewed: str = "") -> dict:
    """Without `reviewed`, fetch and say what would change. With it, use exactly that commit, which
    can also be an older one."""
    home, record = _load(name)
    if "folder" in record:
        raise PluginError(f"{name} runs from {record['folder']}; change it there")
    repo, path, old = home / "repo.git", record["path"], record["commit"]
    if not reviewed:
        _git("fetch", "-q", "--prune", "origin", "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*", repo=repo)
        new = _git("rev-parse", "--verify", f"{record['ref'] or 'HEAD'}^{{commit}}", repo=repo).strip()
        files = _git("diff", "--name-status", old, new, "--", path or ".", repo=repo).splitlines()
        if not files:
            return {"name": name, "commit": old, "state": "current"}
        needs = _manifest(_git("show", f"{new}:{path + '/' if path else ''}{MANIFEST}", repo=repo))["needs"]
        return {"name": name, "state": "available", "from": old, "to": new, "files": files, "needs": needs,
                "review": f"git -C '{repo}' diff {old} {new} -- '{path or '.'}'"}
    if not re.fullmatch(r"[0-9a-f]{40}", reviewed):
        raise PluginError("--reviewed takes the full commit ID that you read")
    new = {k: record[k] for k in ("source", "path", "ref")} | {"commit": reviewed}
    m = _export(repo, reviewed, path, _folder(home, new))
    if m["name"] != name:
        raise PluginError(f"the plugin is called {m['name']} at that commit")
    _activate(home, record, new, _workspace())
    for folder in (home / "code").iterdir():
        if folder.name not in (old, reviewed):  # a call that is still running keeps its files
            shutil.rmtree(folder)
    return _describe(m, new) | {"state": "updated"}


def fork(name: str, target: Path) -> dict:
    """Copy the version in use to a new Git repository of the user's, and run it from there."""
    home, record = _load(name)
    if "folder" in record:
        raise PluginError(f"{name} already runs from {record['folder']}")
    target = target.expanduser().absolute()
    if target.exists():
        raise PluginError(f"{target} already exists")
    _export(home / "repo.git", record["commit"], record["path"], target)
    _git("init", "-q", repo=target)
    _git("add", "-A", repo=target)
    _git("-c", "user.name=Personal Agent", "-c", "user.email=pa@localhost", "commit", "-q", "-m",
         f"Copy {name} from {record['source']} at {record['commit']}", repo=target)
    new = {"folder": str(target.resolve())}
    _activate(home, record, new, _workspace())
    for part in ("repo.git", "code"):
        shutil.rmtree(home / part)
    return _describe(_read(target), new)


def remove(name: str) -> dict:
    home, record = _load(name)
    _unlink(record)
    with tempfile.TemporaryDirectory(dir=_root(), prefix=".remove-") as tmp:
        home.rename(Path(tmp) / name)
    kept = [str(p) for p in (data_dir(name), Path(record.get("folder", ""))) if p.is_absolute() and p.exists()]
    return {"name": name, "removed": True, "kept": kept}


def installed() -> list[dict]:
    out = []
    for name in names():
        try:
            home, record = _load(name)
            out.append(_describe(_read(_folder(home, record)), record))
        except (ValueError, OSError) as e:
            out.append({"name": name, "error": str(e)})
    return out


def execute(name: str, args: list[str]) -> int:
    """Replace this process with the plugin's command. Returns only when that is not possible."""
    try:
        home, record = _load(name)
        folder = _folder(home, record)
        run = _read(folder)["run"]
        if not run:
            raise PluginError(f"{name} has skills but no command")
        data = data_dir(name)
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Keep this package's own Python environment out of the plugin's.
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", os.defpath).split(os.pathsep)
                                      if p != str(Path(sys.prefix) / "bin"))
        env["PA_PLUGIN_DATA"] = str(data)
        argv = [a.replace("{plugin}", str(folder)) for a in run] + args
        os.execvpe(argv[0], argv, env)
    except (ValueError, OSError) as e:
        print(f"pa {name}: {e}", file=sys.stderr)
        return 1


@command("plugin")
def _plugin(p):
    p.description = "Add optional commands and skills. A plugin runs with your permissions and has no sandbox."
    sub = p.add_subparsers(dest="action", required=True)
    ls = sub.add_parser("list", help="installed plugins")
    ls.add_argument("--available", action="store_true", help="the plugins in the catalog instead")
    a = sub.add_parser("add", help="install from the catalog, a Git repository or a local folder")
    a.add_argument("source", help="catalog name, Git URL, or a folder that starts with . / or ~")
    a.add_argument("--path", default="", help="the plugin's folder inside the Git repository")
    a.add_argument("--ref", default="", help="branch, tag or commit to follow (default: the default branch)")
    a.add_argument("--dry-run", action="store_true", help="show what it is and needs without installing it")
    u = sub.add_parser("update", help="show what an update changes, or switch to a commit you read")
    u.add_argument("name")
    u.add_argument("--reviewed", default="", metavar="COMMIT", help="use exactly this commit")
    f = sub.add_parser("fork", help="copy an installed plugin to your own folder and use that copy")
    f.add_argument("name")
    f.add_argument("folder", type=Path)
    sub.add_parser("remove", help="uninstall; its data stays").add_argument("name")

    def run(args):
        try:
            out = {"list": lambda: {"available": available()} if args.available else {"installed": installed()},
                   "add": lambda: add(args.source, args.path, args.ref, args.dry_run),
                   "update": lambda: update(args.name, args.reviewed),
                   "fork": lambda: fork(args.name, args.folder),
                   "remove": lambda: remove(args.name)}[args.action]()
        except (ValueError, OSError, subprocess.TimeoutExpired, tarfile.TarError) as e:
            out = {"error": str(e)}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return int("error" in out)
    p.set_defaults(func=run)
