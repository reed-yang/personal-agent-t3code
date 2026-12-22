#!/usr/bin/env python3
"""Identify the session from the first real user prompt in its transcript."""
import json
import sys


def role(transcript):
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
                    # T3 can prepend a provenance note to the delegated task.
                    return "worker" if "PA-TASK" in content else "front"
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return "unknown"


if __name__ == "__main__":
    try:
        print(role(json.load(sys.stdin).get("transcript_path") or ""))
    except Exception:
        pass
