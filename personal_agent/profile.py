"""The owner's profile: `$PA_CONFIG_DIR/profile.toml` merged over built-in defaults.

Every key is documented in `examples/profile.toml` (the same text as
`templates/profile.toml`, which `pa init` copies when no profile exists).
Path values have `~` expanded. Keys this module does not know are kept as
they are, so other modules can read their own sections.
"""
import copy
import os
import re
import tomllib
from pathlib import Path

from . import t3cli
from .paths import config_dir

TEMPLATES = Path(__file__).resolve().parent / "templates"

DEFAULTS = {
    "agent": {"name": "PA", "language": "English", "reply_max_lines": 8},
    "workspace": {"inbox": "~/personal-agent/inbox", "cards": ""},
    "t3": {"bin": "", "base_dir": ""},
    "models": {
        # Built-in T3 provider instances: "claudeAgent" (Claude Code) and "codex".
        "front": {"provider": "claudeAgent", "model": "claude-opus-5-5", "effort": "high"},
        "worker": {"provider": "codex", "model": "gpt-6-astra", "effort": "high"},
    },
    "autonomy": {"level": "ask", "notes": []},
    "modules": {"cards": False, "sweep": False, "brief": False},
    "plugins": {"catalog": "https://github.com/reed-yang/personal-agent-plugins"},
    "services": {"label_prefix": "local.personal-agent"},
}

AUTONOMY_LEVELS = ("ask", "trusted")
LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*$")

# Languages whose replies are checked by the reply guard: (substring of the
# lowercased language name, script name, regex character class). Languages
# written in Latin script, or not listed here, are not checked.
SCRIPTS = [
    (("chinese", "mandarin", "cantonese", "中文", "汉语", "漢語"), "Han", r"[㐀-鿿]"),
    (("japanese", "日本語"), "Japanese", r"[぀-ヿ㐀-鿿]"),
    (("korean", "한국어"), "Hangul", r"[가-힣ᄀ-ᇿ㄰-㆏]"),
    (("russian", "ukrainian", "belarusian", "bulgarian", "macedonian", "kazakh", "kyrgyz",
      "mongolian", "tajik", "русский", "українська"), "Cyrillic", r"[Ѐ-ӿ]"),
    (("greek", "ελληνικά"), "Greek", r"[Ͱ-Ͽἀ-῿]"),
    (("arabic", "persian", "farsi", "urdu", "pashto", "العربية", "فارسی"), "Arabic",
     r"[؀-ۿݐ-ݿ]"),
    (("hebrew", "yiddish", "עברית"), "Hebrew", r"[֐-׿]"),
    (("hindi", "marathi", "nepali", "sanskrit", "हिन्दी"), "Devanagari", r"[ऀ-ॿ]"),
    (("bengali", "bangla"), "Bengali", r"[ঀ-৿]"),
    (("tamil",), "Tamil", r"[஀-௿]"),
    (("thai", "ไทย"), "Thai", r"[฀-๿]"),
    (("georgian",), "Georgian", r"[Ⴀ-ჿ]"),
    (("armenian",), "Armenian", r"[԰-֏]"),
]


class ProfileError(ValueError):
    pass


def default_path() -> Path:
    return config_dir() / "profile.toml"


def example_text() -> str:
    """The commented example profile that `pa init` copies for a new owner."""
    return (TEMPLATES / "profile.toml").read_text()


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _expand(value: str) -> str:
    return str(Path(value).expanduser()) if value else ""


def parse(text: str, source: str = "profile") -> dict:
    """Merge TOML text over the defaults, validate the known keys and expand `~`."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"{source}: {e}") from None
    prof = _merge(DEFAULTS, raw)
    _validate(prof, source)
    ws = prof["workspace"]
    ws["inbox"] = _expand(ws["inbox"])
    # The card thread's folder sits next to the Inbox folder unless set.
    ws["cards"] = _expand(ws["cards"]) or str(Path(ws["inbox"]).parent / "cards")
    prof["t3"]["bin"] = _expand(prof["t3"]["bin"])
    prof["t3"]["base_dir"] = _expand(prof["t3"]["base_dir"])
    return prof


def load(path: Path | str | None = None) -> dict:
    p = Path(path).expanduser() if path else default_path()
    try:
        text = p.read_text()
    except FileNotFoundError:
        raise ProfileError(f"no profile at {p}; run `pa init` to create one") from None
    return parse(text, str(p))


def _validate(prof: dict, source: str) -> None:
    problems = []

    def need(section: str, key: str, kind, check=None, hint: str = "") -> None:
        sec = prof.get(section)
        if not isinstance(sec, dict):
            problems.append(f"[{section}] must be a table")
            return
        value = sec.get(key)
        if kind is int and isinstance(value, bool) or not isinstance(value, kind):
            problems.append(f"[{section}] {key} must be {kind.__name__}{hint}")
        elif check is not None and not check(value):
            problems.append(f"[{section}] {key} {hint or 'is invalid'}")

    def one_line(v: str) -> bool:
        return bool(v.strip()) and "\n" not in v and "\r" not in v

    need("agent", "name", str, one_line, "must be one non-empty line")
    need("agent", "language", str, one_line, "must be one non-empty line")
    need("agent", "reply_max_lines", int, lambda v: 1 <= v <= 50, "must be between 1 and 50")
    need("workspace", "inbox", str, lambda v: bool(v.strip()), "must not be empty")
    need("workspace", "cards", str)
    need("t3", "bin", str)
    need("t3", "base_dir", str)
    models = prof.get("models")
    if not isinstance(models, dict):
        problems.append("[models] must be a table")
    else:
        for role in ("front", "worker"):
            sec = models.get(role)
            if not isinstance(sec, dict):
                problems.append(f"[models.{role}] must be a table")
                continue
            for key in ("provider", "model", "effort"):
                if not isinstance(sec.get(key), str):
                    problems.append(f"[models.{role}] {key} must be str")
            if isinstance(sec.get("provider"), str) and bool(sec["provider"]) != bool(sec.get("model")):
                problems.append(f"[models.{role}] set provider and model together, or neither")
    need("autonomy", "level", str, lambda v: v in AUTONOMY_LEVELS,
         f"must be one of {', '.join(AUTONOMY_LEVELS)}")
    need("autonomy", "notes", list, lambda v: all(isinstance(n, str) and n.strip() for n in v),
         " of non-empty strings")
    for key in ("cards", "sweep", "brief"):
        need("modules", key, bool)
    need("plugins", "catalog", str, lambda v: bool(v.strip()) and not v.startswith("-"), "must be a Git repository")
    need("services", "label_prefix", str, lambda v: bool(LABEL.match(v)),
         "must be a reverse-DNS style name (letters, digits, dots, hyphens)")
    if problems:
        raise ProfileError(f"{source}: " + "; ".join(problems))


def t3_bin(prof: dict) -> str:
    """The profile's `[t3] bin`, else `$T3_BIN`, else `t3` on PATH, else `~/.local/bin/t3`."""
    return prof["t3"]["bin"] or t3cli.t3_bin()


def t3_home(prof: dict) -> Path:
    """T3's data directory: `[t3] base_dir`, else `$T3CODE_HOME`, else `~/.t3`."""
    return Path(prof["t3"]["base_dir"] or os.environ.get("T3CODE_HOME") or Path.home() / ".t3")


def effort_option(provider: str) -> str:
    """The model option id that carries reasoning effort: Codex calls it `reasoningEffort`,
    Claude and most other drivers `effort`."""
    return "reasoningEffort" if provider.lower().startswith("codex") else "effort"


def script_for(language: str) -> tuple[str, str] | None:
    """(script name, regex character class) for a language not written in Latin script."""
    lower = language.lower()
    for names, script, pattern in SCRIPTS:
        if any(n in lower for n in names):
            return script, pattern
    return None
