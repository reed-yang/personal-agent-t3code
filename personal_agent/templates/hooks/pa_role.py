#!/usr/bin/env python3
"""Tell the front model from a worker by the first task of its T3 thread."""
import json
import os
import re
import sys

INBOX = {{render.py_inbox}}


def is_inbox():
    """The recorded Inbox thread, which T3 can continue in a new session."""
    try:
        with open(INBOX, encoding="utf-8") as f:
            return json.load(f)["threadId"] == os.environ["T3CODE_THREAD_ID"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def role(transcript):
    if is_inbox():
        return "front"
    try:
        with open(transcript, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 400:
                    break
                row = json.loads(line)
                if row.get("type") != "user" or row.get("isMeta") or row.get("isCompactSummary"):
                    continue
                content = row["message"]["content"]
                if isinstance(content, list):
                    content = " ".join(block["text"] for block in content if block.get("type") == "text")
                if isinstance(content, str) and content.strip():
                    # After a change of provider T3 starts with the thread's history, not its first task.
                    if content.startswith("Context handoff"):
                        return "unknown"
                    # T3 can put lines of its own before a delegated task.
                    return "worker" if re.search(r"^PA-TASK\b", content, re.M) else "front"
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return "unknown"


if __name__ == "__main__":
    try:
        print(role(json.load(sys.stdin).get("transcript_path") or ""))
    except Exception:
        pass
