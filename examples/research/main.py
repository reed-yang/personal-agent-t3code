"""Baseline that incorrectly treats a new capture as changed content."""
import json
import sys

report = {"review": [], "unverified": []}
for source in json.load(sys.stdin):
    status = source.get("status")
    if status in ("changed", "recaptured"):
        report["review"].append(source["ref"])
    elif status != "unchanged":
        report["unverified"].append(source["ref"])
json.dump(report, sys.stdout)
