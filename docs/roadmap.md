# Roadmap

Many of the items below already run in the private deployment this project
grew from. They come to the public release once they are separated from that
deployment's data and covered by tests that anyone can run. Each item under
Next says what "done" means.

## Shipped

In v0.2: a private task list, `pa-ask` outcomes that name their source, and
the first, experimental version of [private tool changes](improve.md). See the
[changelog](../CHANGELOG.md). In v0.1:

| Module | What it is |
|---|---|
| Inbox | One pinned T3 thread as the single conversation; rules rendered from `profile.toml`; answer-or-dispatch with async `delegate_task`; results reported in the same thread |
| Memory | `MEMORY.md`, `knowledge/` and, since v0.2, `private/tasks.md` in a git workspace, committed after every turn; view, correct and forget in chat; attribution by source |
| Claude Code hooks | Memory snapshot, post-compaction reminder, reply-language check; trimmed fixed context |
| `pa init` | Profile, workspace, T3 project and Inbox thread in one command; re-render with `--update` |
| Checkpoint relay | Ledger by report version, checks on reported source labels and deadlines, deduplicated signals and confirmation in T3 |
| Confirmation cards | Open decisions as tappable cards in a Plan-mode card thread |
| Health sweep | Every five minutes, no model: failed reads, missed runs, stalled or diverged workflows, overdue decisions, repeated thread failures |
| Daily brief | Overnight work, failures, open decisions and health, as a phone-width report |
| `pa doctor`, `pa routes`, `pa projects` | Read-only host check, route registry, project cache |
| Workflows | `pa-ask.ts` (one question, answer kept in the workflow store) and `relay-toy.ts` (one checkpoint end to end) |

## Next

**Clean-install acceptance.** Done when someone other than the author installs
on a clean Mac and gets a first reply, a background report and a memory commit
on their phone, and when a second kind of host (another macOS version, or a
non-default tool directory and LaunchAgent prefix) passes the same check.

**Research campaigns.** A campaign is registered before it runs: question,
hypotheses, permitted changes, metric, noise plan, budget and stop rules. Each
stage reserves budget, launches on a worker, is checked by a fixed verifier
script, passes a gate, and ends in a phone-width delta report and a checkpoint
(continue, revise or stop). A result within the measured noise is reported as
inconclusive. You can give a standing budget within which the agent decides
checkpoints. Done when a toy campaign on synthetic data, with a toy worker that
needs no GPU, runs end to end on an isolated T3 server without a model,
including a duplicate wake, a restart while waiting, a lost receipt, a budget
cap and a rejected verification.

**Plugins.** [Plugins](plugins.md) carry a command and skills today, with the
video reader as the first one. Next: health checks, settings and macOS permissions,
tried with alerts for Mac dialogs; then workflows, cards and schedules, tried with
research campaigns. Done when those two features install, update, fork and uninstall
as plugins, and removing one also stops its jobs.

**Chores.** A chore template with an offline fake, an idempotency key, the
permissions it needs and how to turn it off, starting with a price and
availability monitor. Its report counts per site what was required, verified
and blocked (`verified + blocked = required`), and it never reports a partial
check as "nothing found". Done when zero-model workflow tests cover the normal
case, a blocked site, a rate limit and a duplicate trigger, and a seven-day run
with known-positive and known-negative controls passes.

**Moving threads to the always-on Mac.** A skill that checks a laptop thread
against T3's thread-move rules (T3 0.1.14 and later), proposes the move with
`t3_thread_handoff`, and confirms the first run on the Mac before saying the
laptop can close; for servers without thread moves, a new thread from a
written summary. Done when a round trip from laptop to Mac and back completes
with the first run confirmed each way.

**Multi-host workers and an outage watcher.** Worker recipes for linked Linux
and GPU hosts, and a watcher on a second machine that checks the Mac's T3
environment descriptor and the sweep's heartbeat and alerts through its own T3
server when the Mac goes down. Done when a recipe is reproduced on a host the
author does not own.

**Notification forwarding.** Important macOS notifications and dialogs as
classified alerts in the conversation, with allow and deny lists by app;
notification bodies never leave the Mac. Done when it is opt-in and reports
what it could not read.

**Self-improvement through chat.** [Private tool changes](improve.md) support
a local replay and rollback exercise. Next, verify that a fresh Inbox can
dispatch a change, explain which revision passed, use it in a later task and
undo just that change from chat. Keep unattended code execution disabled
until a worker can be isolated from the verifier, active selection and grants.

**More providers and channels.** Memory and compaction hooks for front models
other than Claude Code, and decision cards inside the main conversation,
which would retire the separate card thread.

## Later

- Outward actions (send, book, pay) bound to an exact object and a one-time
  approval card, and technical limits on spending that do not rely on the
  model following its rules.
- An enforced size budget for `MEMORY.md`, a page to browse and edit memory
  outside the chat, and recall checks.
- Usage-aware triggers: wake a chosen thread when a subscription's weekly
  allowance is about to reset unused.
- GUI automation on the Mac (clicks, typing, screenshots) with permissions you
  grant explicitly.
- Detecting and restarting a stopped T3 service.
- A reviewer from a second model family for research promotions and
  conclusions.
- Pull request watch, review and merge decisions in the conversation.

## Upstream

Some gaps are better closed in T3 itself, through its issue and discussion
channels: push notifications for workflow `ask`, a provider and model field
for scheduled tasks, and a documented command to answer or dismiss a pending
question (which would replace the one internal interface the card job uses).
See [t3-integration.md](t3-integration.md#gaps-worked-around).

Want to take one of these on? See [recipes.md](recipes.md) and
[CONTRIBUTING.md](../CONTRIBUTING.md), and open an issue first for anything
large.
