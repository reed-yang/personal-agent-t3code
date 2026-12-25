# personal-agent-t3code

**A personal agent that lives on your own always-on Mac, built on T3 Code and run entirely from your phone.**

You talk to one conversation in the T3 mobile app. Behind it, an agent on a Mac
you own answers small requests itself, hands larger work such as code changes,
research and errands to background agents, and reports the result in the same
thread. It works with your logged-in sessions, your files and repositories, and
the machines you link to it. It remembers what you tell it in plain Markdown
that you can read, correct and roll back. You never open a terminal to keep it
going: you only chat.

An unofficial add-on for T3 Code.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Roadmap](#roadmap) · [Recipes](docs/recipes.md) · [Contributing](CONTRIBUTING.md)

<p align="center">
  <img src="assets/hero.png" width="100%" alt="Three moments in the same PA Inbox thread in the T3 mobile app. Errands with your own accounts: asked to get a return label printed, the agent delegates the task to a background agent and replies that the label went to a local print shop from your mail account with the PDF attached, that you bring the box after 10:00 and give your name, and that it will tell you when the shop replies with a price. Careful cleanup, then one decision: after a cancelled trip it removed 15 cancelled flights from the flight tracker and two calendars, each matched to a cancellation e-mail with a backup made first, kept the two returns that are still valid, and a question card asks which return to keep, with Saturday 9:40 recommended. Memory you can read and correct: asked what it remembers, it lists four items from MEMORY.md with their sources and dates; told to forget the old address, it confirms in one line.">
</p>
<p align="center"><sub>Illustration with fictional content.</sub></p>

## Why

Hosted personal agents run on the vendor's machine, with the vendor's browser
and storage. They start without your logged-in sessions, without the
repository holding your uncommitted work, and without the GPU server you run
experiments on. When a website blocks the vendor's browser, the task stops.

An always-on Mac at home already has all of that. An agent that runs there uses
those sessions instead of rebuilding them, and you decide which models and
providers it uses and what leaves the machine. The same agent can triage your
mail, fix a failing test and start a nightly experiment on a linked GPU host,
because all three are programs on machines you own.

[T3 Code](https://github.com/pingdotgg/t3code) is the base. It is a desktop, web
and mobile front end for coding agents such as Claude Code and Codex, and it has
grown into a runtime for them: durable threads, background agents that wake
their parent when they finish, scheduled tasks, workflows with durable waits,
linked machines, inline HTML reports, private secret cards, and a phone app
with question cards and push notifications. This project adds the rest of a
personal agent: one conversation as the front door, a memory, rules for when
to ask and when to act, and health checks. It is an add-on to stock T3 Code,
not a fork, and it works with the official app and any provider T3 supports.

It assumes you can only chat. The agent works through its own tool and setup
problems, and asks you only for what needs you: a sign-in, a payment or
anything irreversible, or a decision that changes direction. Each of those
arrives as one tappable card with a recommendation.

More in [docs/motivation.md](docs/motivation.md).

## What it does

**One conversation.** One pinned thread that never ends is the whole interface.
A strong model reads every message, answers small requests in a few lines, and
hands anything larger to background agents. It tells you in one line what it
started; when a background agent finishes, its completion wakes the thread and
you get the result, not the process. Details come as a report sized for a phone
screen. *Available.*

**Memory you can read, correct and version.** Every session in the workspace
loads `MEMORY.md`, including workers. Topic notes in `knowledge/` are read as
needed. The front model keeps open tasks in `private/tasks.md`, outside that
shared context. This is a [prompt rule, not an access restriction](docs/trust-model.md#memory-and-forgetting).
Claude Code commits memory changes to git after each turn. Ask what the agent
remembers, correct it or tell it to forget something. Only your own words set
preferences; a worker's report is dated evidence about what works on your machine.

**Background agents for coding and chores.** Code changes go to T3 coding
agents on branches and worktrees of your repositories on the Mac, so work
continues while your laptop is closed. Errands such as mail or calendar work
go to background agents that read what the memory already knows about your
accounts. Recurring work runs as T3 scheduled tasks bound to the conversation.
*Available. Coming: ready-made chores such as price monitors that count what they
verified and what was blocked, and never report a partial check as "nothing
found".*

**Human-guided auto-research.** You give the question, your hypotheses and a
budget. A T3 workflow runs each stage on a linked GPU or CPU host, a fixed
verifier script checks the evidence, results are compared against a measured
noise floor, and a short visual report reaches your phone at each checkpoint.
You continue, revise or stop, or set a standing budget within which the agent
decides. *Coming: it runs in the deployment this project grew from and is being
generalized for release.*

**Self-improvement through chat.** The Inbox remembers preferences and can
record a defect in a private tool. The experimental [`pa improve` commands](docs/improve.md)
prepare an isolated Git worktree, compare a reviewed script with the active
version on the same offline cases and let you undo a switch. Try the synthetic
research citation example first. Scripts run with your local permissions.
*New in v0.2, experimental.*

**Plugins.** Features outside the core, such as reading a video for you, are
[plugins](docs/plugins.md). Ask for one and the agent installs it from the
[catalog](https://github.com/reed-yang/personal-agent-plugins) at a pinned commit and shows you the changes before
an update. Copy it to make it your own, or write one: any Git repository or local
folder works. A plugin runs with your permissions. *New, not in a release yet.*

**Daily brief, health checks and decision cards.** Each morning a brief lists
what ran, what failed, what is waiting for you and the state of the system. A
health sweep runs every five minutes without a model and reports missed
schedules, stalled runs and overdue decisions. When a workflow needs your
decision, it arrives as a card. The relay checks deadlines and filters
duplicate replies. It relies on the model to report your choice. See the
[trust model](docs/trust-model.md). *Available as opt-in modules.*

## Quick start

You need an always-on Mac running T3 Code, the T3 mobile app, a Claude Code or
Codex login on the Mac, and [uv](https://docs.astral.sh/uv/).

```sh
t3 up        # set up remote access and the T3 background service
t3 pair      # scan the printed QR code with the T3 app on your phone
uv tool install git+https://github.com/reed-yang/personal-agent-t3code
pa init      # write ~/.config/personal-agent/profile.toml and stop for review
pa init      # create the Inbox workspace, register it in T3 and start the Inbox thread
```

Then open the T3 app, find the new thread "PA Inbox" and pin it. Say hello.
That thread is your agent from now on.

The first `pa init` copies the [example profile](examples/profile.toml) and
stops so you can review it; `pa init --yes` continues with the example's values
instead. The default profile uses Claude Code for the conversation and Codex
for background agents. If you use only one of them, set your models in the
profile before the second run.

`pa doctor` checks the setup without changing anything. [docs/install.md](docs/install.md)
covers each step in detail, push notifications through T3 Connect, and the
optional modules (confirmation cards, health sweep, daily brief).
[docs/configuration.md](docs/configuration.md) lists every setting in
`profile.toml`.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture-dark.svg">
  <img src="assets/architecture-light.svg" alt="Architecture diagram. Your phone's T3 mobile app reaches the T3 server on an always-on Mac by pairing or T3 Connect. A message goes through the T3 server to the Inbox thread, whose front model and rules answer it or dispatch background agents with delegate_task; an agent's completion wakes the thread and the result comes back in the same thread. The Inbox loads MEMORY.md every turn, reads topic notes and open tasks as needed and commits changes to git. pa jobs (health sweep, daily brief, card relay, no model) send findings, the brief and card taps to the Inbox, and T3 workflows send checkpoints that need you. Background agents can run on an optional linked Linux or GPU host through an environment link." width="100%">
</picture>

- **The Inbox thread** is a normal T3 thread in a private workspace on the Mac.
  Its rules tell the front model when to answer, when to dispatch, how to write
  for a phone, and when to ask you.
- **Background agents** are started with T3's `delegate_task` in async mode.
  Each gets a short brief, works in its own branch or worktree when it touches
  a repository, and returns a result, an optional report and lessons learned.
- **The `pa` command** does the deterministic parts without a model: it relays
  workflow decisions exactly once, shows them as confirmation cards, runs the
  health sweep, builds the daily brief and checks the host.
- **Memory** is Markdown in the Inbox workspace. Claude Code hooks commit
  changes, warn about oversized files and show open tasks to the front model
  after compaction.

The full picture, including every message type, is in
[docs/architecture.md](docs/architecture.md). How the never-ending conversation
stays affordable is in [docs/context-and-memory.md](docs/context-and-memory.md),
and which T3 features are used for what is in
[docs/t3-integration.md](docs/t3-integration.md).

## Recipes and ecosystem

The core is one conversation, a memory and a few deterministic tools. What makes
a personal agent useful is everything people teach it to do, and that is where
contributions count most:

- **Chores**: a recurring job with an offline fake, a stated set of permissions
  and an honest partial report. Price monitors, mail triage, backup checks.
- **[Plugins](docs/plugins.md)**: a command, a skill that teaches the agent one task, or
  both, such as reading a video and returning a phone digest.
- **Research campaign templates and workers**: a registered question, a budget,
  stop rules, a verifier, and a worker that runs on a linked host.
- **Host recipes**: tested setups for other machines and networks, such as a
  Linux GPU worker linked to the Mac.
- **Memory and knowledge layouts**: empty templates for topics like mail,
  calendar or travel accounts, with fields for source and date checked.

[docs/recipes.md](docs/recipes.md) explains how to write each one and what
evidence a contribution needs. [CONTRIBUTING.md](CONTRIBUTING.md) has the
development setup and the pull request checklist. Not a coder? A setup report
from a machine we have not tested, or a request for a chore you want, helps
too: open an issue.

## Roadmap

**v0.2 (this version):** open tasks kept out of the context that background
agents load, `pa-ask` results that say how a question closed, a relay that ties
every reply to its question, and the experimental `pa improve`. The
[changelog](CHANGELOG.md) lists the changes and how to upgrade.

**v0.1:** the Inbox (one pinned thread, a rules template, Markdown memory
committed after each turn, Claude Code hooks), `pa init`, the checkpoint relay,
confirmation cards, the health sweep, the daily brief, `pa doctor`, routes, the
project cache, and the `pa-ask` and `relay-toy` workflows.

**Coming:**

- Research campaigns: registration, the stage workflow with a fixed verifier
  and noise floor, phone reports, and a toy worker that runs without a GPU.
- Chores: price and availability monitors with per-site counters, and
  outward actions (send, book, pay) bound to an exact object and a one-time
  approval card.
- Moving threads from a laptop to the always-on Mac with T3 thread moves,
  after a preflight check.
- Multi-host workers on linked Linux and GPU machines, and an outage watcher
  on a second machine that reports when the Mac goes down.
- Notification forwarding: important macOS notifications and dialogs as
  classified alerts in the conversation.
- Self-improvement: exercise the private tool review and rollback path
  through a live Inbox before enabling autonomous code changes.
- More providers and channels: memory and compaction hooks for providers
  other than Claude Code, and decision cards inside the main conversation.

Details and acceptance criteria are in [docs/roadmap.md](docs/roadmap.md).

## Trust

The agent runs with your macOS user's access to files, signed-in tools and
linked machines; that access is the point of running it on your own Mac.
Everything the agent reads, including your messages, its memory, files and
command output, goes to the model provider you choose; the `pa` tool itself
talks only to your local T3 server. How much the agent may do without asking is
yours to set in `profile.toml`, and [docs/trust-model.md](docs/trust-model.md)
explains what is enforced, what is an instruction to the model, and how to
restrict it further.

## Contributing

Contributions of every size are welcome: a recipe, a host report, a bug fix, a
sharper sentence in the docs. Start with [CONTRIBUTING.md](CONTRIBUTING.md).
Report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). T3 Code is a separate project with its own license and
trademark policy; this add-on does not include or modify its code.
