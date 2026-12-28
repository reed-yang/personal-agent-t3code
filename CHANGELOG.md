# Changelog

## 0.3.1 (2026-12-28)

Tested with T3 Code 0.1.18. To upgrade:

```sh
uv tool upgrade personal-agent-t3code
pa init --update
```

To go back, run
`uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code@v0.3.0`,
then `pa init --update` again.

- **A question written on a card can be answered.** When you write a note on a decision card instead of
  choosing, the message to the Inbox now includes the question's text and options. The decision stays open.
- **The brief's JSON names each open decision** by `runId`, `wait` and `version`, so the agent can check it
  directly.
- **Workers are recognized by their first task.** A thread that only mentions `PA-TASK` was treated as a
  worker. So was the Inbox after a change of provider, when its history contained the marker. The end of a
  worker's turn no longer commits the front model's unfinished memory edits.
- **Workers load less.** With Claude Code at the front, `AGENTS.md` now holds only the worker rules for Codex
  workers; with Codex at the front, `CLAUDE.md` does. The front model's file still holds all rules.

## 0.3.0 (2026-12-28)

Tested with T3 Code 0.1.16, 0.1.17 and 0.1.18. To upgrade:

```sh
uv tool upgrade personal-agent-t3code
pa init --update
```

From 0.3.0a1, which was installed from a tag, run
`uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code`
instead of the first command.

To go back to 0.2.0, run
`uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code@v0.2.0`,
then `pa init --update` again. Installed plugins stay on disk, and 0.2.0 does not run them.

- **Plugins.** `pa plugin` installs optional commands and skills from a catalog, any Git repository or a
  local folder, each with its own dependencies. The first one reads public videos and podcast episodes:
  `pa plugin add video`. See [plugins](docs/plugins.md). The new Inbox rules tell the agent how to add and
  update them.
- **The daily brief lists the threads that wait for you.** It looked for a thread status that T3 does not
  report, so the list was always empty.

## 0.2.0 (2026-12-22)

Tested with T3 Code 0.1.16 and 0.1.17. To upgrade from 0.1.0:

```sh
uv tool upgrade personal-agent-t3code
pa init --update
```

From 0.2.0a1, which was installed from a tag, run
`uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code`
instead of the first command.

The new Inbox rules are required: the old ones call `pa relay answer` without
naming the question, and that is now an error. If you copied `pa-ask.ts` into
your T3 workflows folder, copy it again.

To go back to 0.1.0, run
`uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code@eb0045a`,
then `pa init --update` again. The 0.1 rules do not read `private/tasks.md`, so move its
section back into `MEMORY.md`.

### Changed

- **Open tasks moved out of `MEMORY.md`.** They live in `private/tasks.md`,
  so background agents no longer load them. The rules, not file permissions,
  keep that file to the front model. `pa init` and `pa init --update` move an existing `## Open tasks` section
  once, after committing the old version. See
  [context and memory](docs/context-and-memory.md).
- **`pa-ask` says how a question closed.** `source` is `answer`, `late`,
  `default` or `withdrawn`. A withdrawn question never returns the default
  choice, and a question closes at its recorded deadline even when it was
  delivered late. Check `source` before acting on `choice`.
- **`pa relay answer` needs `--run`, `--wait` and `--version`.** A late reply can
  no longer reach the question that came after it.
- **`pa doctor` reports what it could not read.** `workflows_enabled` and
  `linked_environments_enabled` are `true`, `false` or `null`, and `--require`
  reports `X-unknown` for `null`. From T3 0.1.16, linked environments follow
  T3's managed policy, because the user setting was retired.

### Added

- **`pa improve` (experimental).** Records a correction to a private
  single-file tool, prepares a Git worktree for the fix, replays the same
  offline cases against both versions, and switches or restores the active
  commit. See [improving a private tool](docs/improve.md).

### Fixed

- Confirmation cards work again on current T3 versions. T3's apps no longer have
  a Plan mode switch, so the add-on turns it on in the card thread. (Not in 0.2.0a1.)
- `pa doctor` and `pa sweep` check the T3 server that the `t3` command uses. They
  always read port 3773 and `~/.t3`, even with another port or data directory.
  (Not in 0.2.0a1.)
- An older report can no longer reopen a decision that a newer one replaced.
- A cancelled, closed, overdue or unreadable run no longer holds up the queue of
  decisions.
- An answer, a card or a card tap that was interrupted halfway is finished by the
  next attempt instead of being lost.
- Errors from `t3` never repeat the text of your reply.
- `pa init` keeps the recorded Inbox when T3 cannot be reached, instead of
  starting a second one.
- The trust model says what the relay checks: labels reported by the model,
  not the identity of the person who replied.

## 0.1.0

First release: the Inbox, memory in a git workspace, Claude Code hooks,
`pa init`, the checkpoint relay, confirmation cards, the health sweep, the
daily brief, `pa doctor`, `pa routes` and `pa projects`.
