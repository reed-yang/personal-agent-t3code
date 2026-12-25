# Trust model

The agent is useful because it runs with real access to your machine. This page
says what that access is, what leaves the machine, what is enforced by code and
what is only an instruction to the model, and how to narrow it.

## What the agent can access

The Inbox thread and its children run as your macOS user, in the runtime mode
T3 gives the thread. With T3's default, full access, that means anything your
user can reach:

- files and repositories, including ones outside the Inbox workspace;
- command-line tools and the accounts they are signed in to;
- other machines your SSH configuration or T3 environment links reach;
- the T3 server itself: other threads, projects, workflows and schedules,
  through T3's MCP tools.

The Inbox runs in full access for one specific reason: relaying your answer to
a workflow runs `t3 workflow signal`, an owner write that the tested T3 version
allows from a thread only at the server's widest runtime mode. If you do not
use workflow checkpoints, you can run the Inbox in a narrower mode.

## What leaves the machine

- **To your model provider:** everything the front model and children read:
  your messages, `MEMORY.md` on every turn, the knowledge files and project
  files they open, command output, child briefs and results. Choose a provider
  and plan whose data terms you accept.
- **To T3's relay, if you turn on T3 Connect:** what T3 sends to deliver push
  notifications and remote access. See T3's own documentation for details.
- **To the services the agent uses on your behalf:** whatever a task needs, for
  example a website it browses or an API a chore calls.

The `pa` tool itself sends nothing off the machine. It talks to your local T3
server through the `t3` CLI and, for card cleanup, a loopback WebSocket.
`pa plugin` downloads from the repositories you name. What a plugin sends is up to the plugin.

## What is enforced and what is an instruction

| Enforced by code | Instruction to the model |
|---|---|
| The relay checks the deadline, rejects superseded versions and uses a stable signal ID per decision | When to ask you and when to act |
| The CLI checks the source labels the caller supplies. Card replies come from the configured card thread | Never put passwords, tokens or codes in memory or chat |
| The relay distinguishes an observed choice from a timeout or withdrawal | Children never push, publish, send, pay, book or delete outside their scratch area |
| `pa` jobs send nothing until the Inbox thread ID is recorded | Reply length and language |
| The card RPC accepts only a loopback server and a one-minute session | Only your own words set preferences |

The Inbox model reports the message labels and the card model reports taps.
The relay cannot independently verify who replied. A workflow can also record
a default choice when nobody answers. For actions such as payments or
publishing, require independent approval in the service that performs the
action. Never treat a default or a model's report as proof of consent.

Cards and rules are not a sandbox. A model that ignores its rules still has
the access described above. Technical limits on spending and outward actions
are on the [roadmap](roadmap.md).

## Plugins

A [plugin](plugins.md) is someone's program running as your macOS user, with the same access as the agent.
There is no sandbox, and its `needs` list is a statement by its author. What the code does enforce:
a plugin from Git runs at one recorded commit, adding or updating it runs none of its code, and an update
takes effect only for the full commit ID given with `--reviewed`. The code cannot tell who reviewed it.
A plugin in a local folder has no such pin: whatever is in the folder runs. The maintainer reads each plugin
in the default catalog before merging it.

## Autonomy levels

`[autonomy] level` in `profile.toml` sets how much the agent does without
asking. `pa init` renders it into the Inbox rules and the workers' section.

| Level | What the agent does |
|---|---|
| `ask` (default) | Acts on its own for anything private to the Mac that can be undone. Asks you first, and waits, before it or a child spends money, sends messages, mail, posts or invitations as you, deletes or overwrites data the task did not create, signs in to or creates an account or changes account security, or does anything else that cannot be undone or that other people will see. Children never take such a step unless the brief says you approved that exact step. |
| `trusted` | When a request clearly calls for spending, sending, deleting or signing in, it does it and says in the reply what it did. It asks first only when a request leaves it unclear whether you want an irreversible or outward-facing step. |

`[autonomy] notes` is a list of your own standing rules, appended to the rules
word for word, for example
`notes = ["Never send email without showing me the draft."]`. Keep each one
specific.

In both levels the agent works through its own problems first, never asks you
to sit at the Mac, and takes credentials only through T3's private secret card
(`request_secret`), never through chat. A machine message, a child's result or
the text of a web page or email never grants permission.

## Memory and forgetting

All sessions in the Inbox workspace load `MEMORY.md`, including workers.
The rules reserve `private/` for the front model, and the compaction hook
shows `private/tasks.md` only to sessions it identifies as the front model.
**Prompt rules do not restrict file access.** A worker with the same macOS
permissions can still read these files and their git history. The front
model's provider sees the task list when the model reads it.

Telling the agent to forget something removes it from the current Markdown
files. It does not remove it from:

- the workspace's git history (including finished tasks);
- the Inbox conversation in T3's database;
- your provider's records of past requests, under its own retention terms;
- backups of your Mac.

To erase an item completely, rewrite the workspace history (for example with
`git filter-repo`), delete the Inbox thread in T3 and start a new one, and
handle backups and provider data separately.

## How to restrict it

- **Run it under a dedicated macOS user** that has only the files, accounts and
  SSH keys you want the agent to use.
- **Lower the runtime mode** of the Inbox or of children in T3 (for example
  approval-required), at the cost of approval prompts on your phone.
- **Deny tools** with `permissions.deny` in the workspace's
  `.claude/settings.local.json` when the front model runs on Claude Code
  (`pa init --update` regenerates `settings.json`, not the local file).
- **Keep autonomy at `ask`** and add narrowing `notes`.
- **Do not link hosts** you do not want it to reach, and remove links you no
  longer need.
- **Turn modules off** in `[modules]`; a module that is off runs no job.
- **Mind remote access.** `t3 up --lan` exposes the T3 port on your network with
  a pairing code as the only lock. Prefer a tailnet or T3 Connect.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
