# Changelog

## 0.2.0a1 (2026-12-21)

Alpha. Tested with T3 Code 0.1.16.

The default install stays on 0.1.0 during the alpha. To try this version:

```sh
uv tool install --force git+https://github.com/reed-yang/personal-agent-t3code@v0.2.0a1
pa init --update
```

The new Inbox rules are required: the old ones call `pa relay answer` without
naming the question, and that is now an error. If you copied `pa-ask.ts` into
your T3 workflows folder, copy it again.

To go back, install 0.1.0 with the same command and `@eb0045a`, then run
`pa init --update` again. The 0.1 rules do not read `private/tasks.md`, so move its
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
