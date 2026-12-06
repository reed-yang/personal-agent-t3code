#!/bin/sh
# Stop hook (installed by `pa init`): commit the agent's memory (MEMORY.md and
# knowledge/) to this workspace's git after every turn that changed it, so a
# wrong or lost edit can be found and undone. Silent; never fails the turn.
cd "$CLAUDE_PROJECT_DIR" 2>/dev/null || exit 0
[ -d .git ] || exit 0
git add -- MEMORY.md knowledge >/dev/null 2>&1 || exit 0
git diff --cached --quiet -- MEMORY.md knowledge 2>/dev/null && exit 0
git commit -q -m "memory: snapshot" -- MEMORY.md knowledge >/dev/null 2>&1
exit 0
