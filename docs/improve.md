# Improving a private tool

`pa improve` is an opt-in experiment for small, local Python scripts. Each
tool has a short lowercase name, one `main.py` that reads and writes one JSON
value, and synthetic examples in `cases.json`. Use the standard library only.
Keep personal tools and data out of this repository.

## From a correction to a proposal

Keep one-off requests on the task. Save explicit standing preferences in
memory. For a reproducible defect, record the observed and expected behavior
with a short task reference. Use `--kind correction` for an owner correction,
`failure` for a reproduced failure or `lesson` for an observation. Reuse the
same tool name and descriptions to group reports. A repeated reference counts
once, and an owner correction upgrades a lesson from the same task. Two
distinct lesson references produce a proposal. A correction or
reproduced failure needs only one. The brief can show one pending proposal.

`pa improve status` lists the changes and active commits. `status ID` shows
the evidence and check results. `dismiss ID` closes an unwanted proposal.
No proposal starts a job. Never store messages, credentials or personal data
in the record, fixtures, command line or code.

## Research pilot

Which citations in a draft need another look? A new capture of a blog with
identical text should leave the reading list alone. A revised paper should
prompt review. Keep unavailable sources in a separate list so an incomplete
check cannot be mistaken for a clean one.

The caller supplies one record per pinned reference. `ref` identifies the
reference and its revision within this draft. `status` comes from the
research tool comparing the pinned text with the current local source.
Use `changed` for different content, `recaptured` for the same content in
a new capture and `unchanged` for the same version. Missing, unavailable or
unknown statuses go to `unverified`. PA needs no source text or database
access. This checks source changes only. The author still checks each claim.

Run the following from a checkout with the local `pa` installed. A temporary
state directory keeps this exercise separate from the user's tools. No model,
account, T3 server or real research data is needed.

```sh
export PA_STATE_DIR="$(mktemp -d)"
pa improve init references examples/research
input='[{"ref":"blog-a@1","status":"recaptured"},{"ref":"paper-b@1","status":"changed"}]'
pa improve run references --input "$input"

field() { python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
id=$(pa improve record references --ref draft-a --kind correction \
  --observed "Same text triggers review" --expected "Review changed text" | field id)
work=$(pa improve prepare "$id" | field workspace)
base=$(pa improve prepare "$id" | field base)
cp examples/research/improved.py "$work/main.py"
git -C "$work" commit -qam "Skip identical recaptures in citation review"
rev=$(git -C "$work" rev-parse HEAD)
git -C "$work" diff "$base" "$rev"
```

Inspect the complete change from the base before running it. The last commit
alone can hide an earlier one. In the Inbox, the coding task
edits and commits only `main.py` in the returned workspace. It stops before
checking or activating. T3 dispatch uses the usual Inbox worker instructions.
Only proceed with a trusted review of the exact commit.

```sh
pa improve check "$id" --reviewed "$rev"
pa improve activate "$id" --reviewed "$rev"
pa improve run references --input "$input"
pa improve status "$id"
pa improve undo "$id"
pa improve run references --input "$input"
```

The baseline flags both references. The candidate keeps only `paper-b@1`
in `review`. Check that it fixes `same-blog-text` and `mixed-draft` and
passes all six cases. After undo the original version flags both again.
Undo itself never runs the script.

## What changes

- `init` imports a trusted baseline into private Git history. The original
  source directory stays untouched. Only callers using `pa improve run`
  receive changes. Keep that command and its input format in the topic note.
- `prepare ID --cases FILE` adds new synthetic cases to the existing set
  before editing. Use unique names and the same shape as
  [the example](../examples/research/cases.json). Future changes inherit
  the cases of the active version. A check must reproduce a baseline failure
  and pass every case on the candidate. Two passing versions are inconclusive.
- `activate` checks the full commit, clean worktree and current base again.
  A running call keeps the code it started with. Undo only applies to the
  latest active change for that tool. Start a new proposal if the base moved.
- The ledger, Git repositories and worktrees live under
  `$PA_STATE_DIR/improve/`. The tool does not push or load private code
  during normal PA startup. To stop using a tool, remove its invocation from
  the topic or caller. History stays local.

## Limits

`check` and `run` execute Python with the host user's permissions. Each call
has a temporary home, a minimal environment and a five-second timeout. There
is no filesystem or network sandbox. The commit ID identifies reviewed bytes
but cannot establish who reviewed them. A worker with full access could also
change the ledger. Keep untrusted changes at the proposal stage. Use only
side-effect-free scripts. Activation grants no authority to send, buy, sign
in or change access. A passing replay establishes only the tested examples.
