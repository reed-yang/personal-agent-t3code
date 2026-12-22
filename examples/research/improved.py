"""Report changed citations for review and unverifiable citations separately."""
import json
import sys

report = {"review": [], "unverified": []}
for source in json.load(sys.stdin):
    status = source.get("status")
    if status == "changed":
        report["review"].append(source["ref"])
    elif status not in ("unchanged", "recaptured"):
        report["unverified"].append(source["ref"])
json.dump(report, sys.stdout)
