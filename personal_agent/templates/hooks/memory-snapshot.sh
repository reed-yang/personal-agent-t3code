#!/bin/sh
# Stop hook: commit only memory changes. Never fail the turn.
[ -n "$CLAUDE_PROJECT_DIR" ] || exit 0
# A worker's turn can end while the front model is still editing its memory.
[ "$(python3 -B "$(dirname "$0")/pa_role.py" 2>/dev/null)" != worker ] || exit 0
cd "$CLAUDE_PROJECT_DIR" 2>/dev/null || exit 0
[ -d .git ] || exit 0
set --
for path in MEMORY.md knowledge private; do
    git add -- "$path" >/dev/null 2>&1 || continue
    git diff --cached --quiet -- "$path" 2>/dev/null || set -- "$@" "$path"
done
[ "$#" -gt 0 ] || exit 0
git commit -q -m "memory: snapshot" -- "$@" >/dev/null 2>&1
exit 0
