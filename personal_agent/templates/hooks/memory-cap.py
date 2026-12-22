#!/usr/bin/env python3
"""PostToolUse: ask the front model to shorten a memory file that just grew too long."""
import json
import os
import sys
import time
from pathlib import Path


def main():
    from pa_role import role

    data = json.load(sys.stdin)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data["cwd"])
    over = []
    for name in ("MEMORY.md", "private/tasks.md"):
        try:
            # The time covers every way to write the file, and stays quiet after reads.
            if time.time() - (root / name).stat().st_mtime > 60:
                continue
            size = len((root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            continue
        if size > 5000:
            over.append(f"{name} is {size:,} characters.")
    if over and role(data.get("transcript_path") or "") == "front":
        over.append("Shorten each file to under 5,000 characters. Delete finished task lines.")
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse", "additionalContext": " ".join(over)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # Never fail a tool call.
        pass
