#!/usr/bin/env python3
"""PostToolUse: ask the front model to shorten oversized memory files."""
import json
import os
import sys
from pathlib import Path


def main():
    from pa_role import role

    data = json.load(sys.stdin)
    args = data.get("tool_input") or {}
    named = " ".join(args.get(key) or "" for key in ("file_path", "command"))
    files = [name for name in ("MEMORY.md", "private/tasks.md") if Path(name).name in named]
    if not files or role(data.get("transcript_path") or "") != "front":
        return
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data["cwd"])
    over = []
    for name in files:
        try:
            size = len((root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            continue
        if size > 5000:
            over.append(f"{name} is {size:,} characters.")
    if over:
        over.append("Shorten each file to under 5,000 characters. Delete finished task lines.")
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse", "additionalContext": " ".join(over)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # Never fail a tool call.
        pass
