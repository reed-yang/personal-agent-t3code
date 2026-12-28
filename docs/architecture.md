# Architecture

The add-on has three parts: a **workspace** that holds the agent's rules and
memory, a **thread** in stock T3 Code that runs in that workspace, and a
**`pa` command** that does the deterministic work no model should do. T3
provides everything else: the threads, the child agents, the scheduler, the
workflow engine, the links to other machines and the phone app.

```mermaid
flowchart TB
  user(["You, in the T3 mobile app"])
  sweep["pa sweep<br/>(every 5 min)"]
  sched["T3 scheduled task<br/>(daily brief)"]
  wf["T3 workflows<br/>(pa-ask, relay-toy, yours)"]
  cards["pa relay cards<br/>(every 30 s)"]
  cardthread["Card thread<br/>(Plan mode, optional)"]
  inbox["Inbox thread<br/>(front model)"]
  ws[("Inbox workspace in git<br/>rules, MEMORY.md, knowledge/, private/, hooks")]
  child["Background agents<br/>(delegate_task, async)"]
  relay["pa relay<br/>(checkpoint ledger)"]
  linked["Linked host<br/>(optional)"]

  user <--> inbox
  user <--> cardthread
  sweep -->|"PA-HEALTH v1"| inbox
  sched -->|"PA-BRIEF v1"| inbox
  wf -->|"PA-CHECKPOINT v1"| inbox
  cards -->|"PA-CARD v1"| cardthread
  cardthread -->|"PA-CARD-ANSWER v1"| cards
  cards -->|"PA-CARD-RESULT v1"| inbox
  inbox <--> ws
  inbox -->|"PA-TASK v1"| child
  child -->|"completion wake"| inbox
  child -.-> linked
  inbox -->|"pa relay present / answer"| relay
  relay -->|"t3 workflow signal"| wf
```

## Components

**The Inbox workspace** is a private folder on the Mac with its own git
repository, registered as a T3 project. `pa init` creates it from the profile
in `$PA_CONFIG_DIR/profile.toml`. It holds:

- the rules (`AGENTS.md`, which Codex reads, and `CLAUDE.md` for Claude Code),
  rendered with your agent's name, reply language, reply length, models and
  autonomy level. The front model's file holds all rules. When the front model
  runs in Claude Code or Codex, the other file holds only the worker rules, so
  a worker on the other one does not load the rest;
- `MEMORY.md` for all sessions, `knowledge/<topic>.md` for topics read on
  demand and `private/tasks.md` for the front model's open tasks;
- `.claude/settings.json` and Claude Code hooks: snapshots of memory changes,
  size warnings and a list of open tasks after compaction for the front model,
  and a reply-language check for languages not written in Latin script.

Change `profile.toml` and run `pa init --update` to regenerate rules and
settings. Both forms of `pa init` also [migrate open tasks](context-and-memory.md#upgrading-from-v01)
without resetting memory.

**The Inbox thread** is a normal top-level T3 thread in that project, titled
"<name> Inbox" and started by `pa init` with the front model from
`[models.front]`. You pin it in the app. It is the only thread you talk to.
Its ID is recorded in `$PA_CONFIG_DIR/inbox.json`; until that file exists, no
`pa` job sends anything.

**Background agents** are children started by the front model with T3's
`delegate_task` in async mode, using the worker model from `[models.worker]`.
A child starts in the Inbox workspace or in the project it works on, and makes
its own branch or worktree for git work. With an `environmentId`, it runs on a
linked host instead.

**The `pa` command** is a Python CLI installed with `uv tool install`. Its
subcommands are the parts that must be exact, so they are code, not prompts:

| Command | Purpose |
|---|---|
| `pa init` | Create the profile and Inbox workspace, register the project, start the Inbox thread |
| [`pa improve`](improve.md) | Record private tool defects, replay offline cases and select or undo a reviewed version |
| [`pa plugin`](plugins.md) | List, add, update, fork and remove optional features; each installed one runs as `pa <name>` in its own process |
| `pa doctor` | Read-only check of a T3 server: CLI and server versions, environment descriptor, Labs settings and provider instance names |
| `pa relay present\|answer\|status\|reconcile` | Show decisions in the Inbox, deduplicate replies and settle decisions that closed in T3 |
| `pa relay cards` | Confirmation cards: show each open decision as a tappable card and relay the tap |
| `pa sweep` | Health sweep of the local T3 server |
| `pa brief` | The daily brief |
| `pa routes show\|check\|set` | Which provider instance and model each role uses |
| `pa projects set\|show` | Cache of T3 project IDs and folders, read by the sweep and the brief |

**State** lives in `$PA_STATE_DIR` (default `~/.local/state/personal-agent`):
the relay ledger (SQLite), the sweep's state and `heartbeat.json`, and run
receipts. **Configuration** lives in `$PA_CONFIG_DIR` (default
`~/.config/personal-agent`): `profile.toml`, `inbox.json`, `cards.json`,
`projects.json`, `routes.json` and the optional `hosts.json`,
`expected-runs.json` and `sweep.json`
([configuration.md](configuration.md#files-the-add-on-writes)).

## Message flow

Everything reaches the front model as a message in the Inbox thread. The rules
tell it how to handle each kind.

**A message from you.** The front model answers directly when that takes at
most about three short tool calls: a question, a status check, reading a file.
Anything larger is dispatched.

**Dispatch.** The front model calls `delegate_task` with `mode: "async"` and a
brief that starts with the line `PA-TASK v1`, followed by the objective, the
fields the worker needs, the knowledge files to read, constraints and when to
stop. It records the task in `private/tasks.md`, tells you in one line what it
started, and ends its turn. It does not wait or poll.

**Wake-up.** When a child reaches a terminal state, T3 wakes the parent thread
with the child's final result. The child ends with fixed parts:

- `Result`: at most 15 lines, the answer first;
- `Report`: the path of a longer report, if any;
- `Lessons`: things worth keeping, such as a route on this machine that worked
  or failed and why;
- `Question`: only when the child is blocked on you.

The front model reads `private/tasks.md`, checks one main claim (the file
exists, the quoted output is there), saves the lessons as dated route evidence
and deletes the finished task's line. It reports children that serve one request
together when the last one finishes. A wake that changes nothing you are
waiting for gets no reply.

**Machine messages.** Messages that start with `PA-` come from the add-on, not
from you, and never count as your answer, approval or preference:

| Marker | Sender | What the front model does |
|---|---|---|
| `PA-CHECKPOINT v1` | A workflow that needs a decision | `pa relay present`, renders the report with `html_render`, ends the turn with the question |
| `PA-CHECKPOINT-NEXT v1` | The sweep, when an open decision closed elsewhere and the next one opened | Says how the first ended, shows the next |
| `PA-CARD-RESULT v1` | `pa relay cards`, after you tapped a card or wrote a note on it | Reports the result in one line; answers a question in your note and leaves the decision open |
| `PA-HEALTH v1` | `pa sweep`, on new high findings | Summarizes in at most three lines; asks only if you must act |
| `PA-BRIEF v1` | The daily brief's scheduled task | Builds and shows the brief |
| `PA-SETUP v1` | `pa init`, once | Setup steps such as scheduling the brief; never treated as your words |

**Decisions.** A workflow that needs you posts a `PA-CHECKPOINT v1` record to
the Inbox and opens a T3 `ask`. The record carries the run ID, the wait name,
a report version, the choices, a recommendation and a deadline. `pa relay`
keeps a SQLite ledger keyed by run, wait and report version: one decision is
presented at a time, later ones queue, and older versions are superseded.
The relay skips expired questions and rejects older reports that arrive
out of order. The sweep clears unanswered asks when their runs end.
When you reply in the Inbox, the front model maps your words to one allowed
choice (or asks which one you meant) and calls `pa relay answer`, which:

- checks the source labels supplied by the Inbox model (`user` and either
  `web` or `mobile`);
- answers only the run, wait and version it is given, so a late reply cannot
  reach the next question;
- refuses an answer after the deadline or for a superseded version;
- signals the workflow once, with the ID `<run>:<wait>:v<version>`, and
  confirms with `t3 workflow show`, because a signal can be accepted without
  reaching its wait.

The workflow checks the deadline again. Check `source` in a `pa-ask`
[result](t3-integration.md#workflows-and-the-store) before acting on `choice`.
The relay relies on model reports for both message labels and card taps.
See the [trust model](trust-model.md).

**Confirmation cards** (optional, `[modules] cards`). A second thread, the card
thread, runs in Plan mode, where the agent can ask a blocking question
(`AskUserQuestion` in Claude Code, `request_user_input` in Codex) but cannot
act. It uses the worker model. T3's apps have no switch for Plan mode, so the
card job turns it on before it sends a card.
For each presented decision, `pa relay cards` (every 30 seconds) sends it a
`PA-CARD v1` message; the agent shows it as a tappable question and, when you
tap, prints one `PA-CARD-ANSWER v1` line. The card job relays that answer
through the same ledger with the `card` source and tells the Inbox with
`PA-CARD-RESULT v1`. If you write a note instead of choosing, the message also
carries the question's text and options (up to 2,000 characters), so the front
model can answer you without looking them up. Typing the choice in the Inbox
keeps working. When a decision is settled elsewhere, the card job clears the
card that is still pending. Plan mode and this cleanup are the only uses of an
internal T3 interface
([t3-integration.md](t3-integration.md#the-one-internal-interface)).

**Health sweep** (optional, `[modules] sweep`). `pa sweep` runs every five
minutes without a model. It reads T3 through its CLI (`t3 workflow
list|questions|show`, `t3 thread list|show` for the projects in the cache) and
reports:

- a CLI call that failed, as a finding rather than an empty result;
- a problem reported by `pa doctor` for the host;
- a scheduled run listed in `expected-runs.json` that was due and left no
  receipt;
- a workflow run that stopped making progress, or paused while its step
  thread kept working;
- a decision still open past its deadline;
- a thread that failed repeatedly in the last 24 hours.

New high findings go to the Inbox as one `PA-HEALTH v1` message, at most one
every 30 minutes. The sweep writes `heartbeat.json` last, so a stale heartbeat
means the sweep itself stopped. It repairs nothing on its own.

**Daily brief** (optional, `[modules] brief`). The front model creates a T3
scheduled task bound to the Inbox thread, daily at 08:00 unless you name
another time, with `freshSession: false` so it never clears the conversation.
Each run posts `PA-BRIEF v1`. The front model refreshes the project cache from
`t3_project_list` (`pa projects set`), runs `pa brief --due HH:MM --json`,
shows the returned report with `html_render`, and summarizes within
`reply_max_lines`: overnight work, failures, open decisions and, with the
sweep on, health. The brief records a receipt per due time, so a missed brief
shows up in the next sweep when `expected-runs.json` lists it.

## Timers

| Job | How it runs | Interval |
|---|---|---|
| Health sweep | Per-user LaunchAgent running `pa sweep` | 5 minutes |
| Card job | Per-user LaunchAgent running `pa relay cards` | 30 seconds |
| Daily brief | T3 scheduled task bound to the Inbox thread | Daily, 08:00 by default |
| Your recurring chores | T3 scheduled tasks or workflow schedules | Your choice |

The LaunchAgents are labeled `<label_prefix>.sweep` and `<label_prefix>.cards`
(`[services] label_prefix`, default `local.personal-agent`). Nothing runs on a
timer for a module you leave off; all modules are off by default.

## Where things run

Everything runs on one Mac: the T3 server, the Inbox, the `pa` jobs
and the memory. A child agent can run on a linked host through a T3
environment link, which T3 supports today; reports are rendered on the Mac,
because an `html_render` report is viewable only from the environment that
produced it. Worker recipes for linked hosts and an outage watcher on a second
machine are on the [roadmap](roadmap.md).
