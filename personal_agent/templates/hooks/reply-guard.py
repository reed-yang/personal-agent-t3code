#!/usr/bin/env python3
"""Stop hook (installed by `pa init` from the profile): keep replies to the
owner in the owner's language when that language is not written in Latin
script.

A final reply whose prose contains none of the language's script (and at
least 40 Latin letters) is sent back once with a rewrite request;
`stop_hook_active` prevents a second round. Delegated workers (sessions whose
first user message carries `PA-TASK`) report to the agent, not the owner, and
are skipped. For a Latin-script language `SCRIPT` is None and the hook does
nothing; `pa init` then leaves it out of .claude/settings.json.

Each checked reply appends one line of counts, never text or session
identifiers, to $PA_STATE_DIR/replies.log, so reply length and language can be
followed over time without reading the conversation.

Runs on any Python 3.9 or later; it uses only the standard library.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

LANGUAGE = {{render.py_language}}
SCRIPT = {{render.py_script}}
STATE_DIR = os.environ.get("PA_STATE_DIR") or {{render.py_state_dir}}

LATIN = re.compile(r"[A-Za-z]")
# Code, links and paths stay as they are by rule; they do not decide the language.
VERBATIM = re.compile(r"```.*?```|`[^`\n]*`|https?://\S+|\S*/\S+", re.S)
MIN_LATIN = 40


def first_prompt(transcript):
    """The first real user message of the session ("" if unreadable)."""
    try:
        with open(transcript, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 400:
                    break
                o = json.loads(line)
                if o.get("type") != "user" or o.get("isMeta"):
                    continue
                content = (o.get("message") or {}).get("content")
                if isinstance(content, list):
                    content = " ".join(x.get("text", "") for x in content
                                       if isinstance(x, dict) and x.get("type") == "text")
                if isinstance(content, str) and content.strip():
                    return content
    except (OSError, ValueError, TypeError):
        pass
    return ""


def main():
    if SCRIPT is None:
        return 0
    data = json.load(sys.stdin)
    reply = data.get("last_assistant_message") or ""
    prose = VERBATIM.sub(" ", reply)
    script = len(re.findall(SCRIPT, prose))
    latin = len(LATIN.findall(prose))
    # T3 can put a provenance note before a delegated task, so look past the first line.
    worker = "PA-TASK" in first_prompt(data.get("transcript_path") or "")[:2000]
    retry = bool(data.get("stop_hook_active"))
    block = script == 0 and latin >= MIN_LATIN and not worker and not retry
    try:
        log = Path(STATE_DIR) / "replies.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "worker": worker, "retry": retry,
                "chars": len(reply), "lines": len([ln for ln in reply.splitlines() if ln.strip()]),
                "script": script, "latin": latin, "blocked": block}) + "\n")
    except OSError:
        pass
    if block:
        print(json.dumps({"decision": "block", "reason": (
            "Your reply to the owner is not in " + LANGUAGE + ". Send the same reply again in "
            + LANGUAGE + ", keeping code, identifiers and names as they are. Do not apologize, "
            "mention this check, or repeat any tool action.")}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # a broken hook must never fail the owner's turn
        sys.exit(0)
