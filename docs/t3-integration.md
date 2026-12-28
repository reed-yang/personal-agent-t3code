# T3 integration

This add-on is built on stock T3 Code. It installs nothing into T3, patches
nothing, and does not import T3's packages or read its database. It uses the
`t3` CLI, the MCP tools T3 gives models inside a thread, workflow files,
scheduled tasks and the official mobile app.

**Tested with:** T3 Code `0.1.16`, `0.1.17` and `0.1.18` on macOS, with the T3 iOS app. Other
versions are untested; `pa doctor` reports what your server lacks.

## CLI commands

| Command | Who runs it | What for |
|---|---|---|
| `t3 up` | You, once | Set up remote access and the T3 background service |
| `t3 pair` | You, once per device | Print a pairing QR code for the phone (`--tailscale` pairs through Tailscale Serve) |
| `t3 up --connect` or `t3 connect` | You, optional | Sign the Mac in to T3 Connect for push notifications |
| `t3 project add <dir>` | `pa init` | Register the Inbox workspace as a T3 project; "already registered" counts as done |
| `t3 thread start --json --title T --provider ID --model SLUG --option effort=E <project> <message>` | `pa init` | Start the Inbox thread (and the card thread, if enabled) and record its project and thread IDs. For instances whose ID starts with `codex` the option is `reasoningEffort=E` |
| `t3 thread send` | `pa relay`, `pa sweep`, `pa relay cards`, workflows | Post `PA-*` messages to the Inbox or the card thread |
| `t3 thread list`, `t3 thread show` (`--json`) | `pa sweep`, `pa brief`, `pa relay cards`, `pa init` | Read thread state; `pa init` checks that a recorded thread still exists |
| `t3 workflow list`, `show`, `questions` (`--json`) | `pa sweep`, `pa brief`, `pa relay` | Read runs and open asks |
| `t3 workflow start <name> --key K --input JSON` | You | Start a workflow run, for example `relay-toy` ([install.md](install.md#8-optional-modules)) |
| `t3 workflow signal` | `pa relay answer`, `pa relay cards` | Answer an ask, once, with a unique ID; confirmed with `t3 workflow show` |
| `t3 auth session issue`, `revoke` | `pa relay cards` | A one-minute local session for card cleanup (below) |
| `t3 --version` and `/.well-known/t3/environment` | `pa doctor` | Version and capabilities of the local server |

`pa` finds the binary from `T3_BIN`, then `t3` on `PATH`, then
`~/.local/bin/t3`. `pa init` checks `[t3] bin` in the profile first (see
[configuration.md](configuration.md#t3)) and writes the binary it found into
the LaunchAgents as `T3_BIN`. `pa` parses only `--json` output, except for
`signal`, which prints text and is confirmed with `show`. There is no CLI
command to pin a thread; you pin the Inbox in the app.

The Inbox hooks compare `T3CODE_THREAD_ID`, which T3 sets in the environment of
its agents, with the thread in `inbox.json` to recognize the front model. Without
it they use the session's first prompt
([context and memory](context-and-memory.md#budget)).

## MCP tools used by the front model

| Tool | Used for |
|---|---|
| `delegate_task` (with `mode: "async"`), `task_status`, `task_cancel` | Start background agents. An async child wakes its parent when it reaches any terminal state, so the front model never waits or polls. `environmentId` sends a child to a linked host. |
| `t3_thread_read`, `t3_thread_list`, `t3_thread_send` | Read back a bounded slice of the Inbox (to recover context or find the newest human message), find threads, message other threads |
| `schedule_task`, `list_scheduled_tasks` | Recurring work bound to the Inbox (`bindToCurrentThread: true`, `freshSession: false`) |
| `html_render` | Phone-width reports shown inline in the thread (self-contained HTML, up to 512,000 characters) |
| `request_secret` | Ask for a credential through T3's private card; secrets never pass through chat |
| `t3_environment_links` | Find linked hosts and their environment IDs |
| `t3_project_list` | Refresh the project cache before the daily brief |
| Provider question tool (`AskUserQuestion` in Claude Code; `request_user_input` in Plan mode) | A decision as a tappable question card on the phone |

The front model does not use `t3_thread_launch` for work it must report: a
launched thread does not wake the thread that launched it.

## Workflows and the store

Workflows are a Labs feature: turn them on in T3 under **Settings → Labs →
Workflows**. Workflow files go in the `workflows/` folder of the T3 home
(`~/.t3/workflows/` by default). The add-on ships two:

- `pa-ask.ts` asks one question through the Inbox. Read `run.result` from
  `t3 workflow show <run> --json` for that question. The workflow store at
  `pa/ask/<topic>` holds only the outcome recorded last for the topic.
- `relay-toy.ts` runs one checkpoint end to end (Continue, Revise or Stop) and
  acts on the answer once. Use it to test the relay and cards after setup.

Both post their question as a `PA-CHECKPOINT v1` record with a recorded step
that first claims `pa/relay/<run>/<wait>/v<version>` in the store, so a resumed
run does not post twice, and then open a T3 `ask`. Both can write to a file
instead of the Inbox (`sink: "file"`) for tests.

For `pa-ask`, check `source` before acting on `choice`. Delivery time counts
against the recorded deadline. Only `answer` means the user chose `choice`
by that deadline. A late answer (`late`) or a timeout (`default`) gives
`defaultChoice` or `null` if none was set. A withdrawal (`withdrawn`) always
sets `choice` to `null`. If `t3 workflow show` cannot confirm why the question
closed without an answer, T3 pauses the run and retries the `record` step
without writing a default.

A workflow `ask` creates a "Needs you" record in T3 but, in the tested version,
does not push to the phone. That is why decisions go through the Inbox thread,
whose question cards and replies do.

## Scheduled tasks

The daily brief and recurring chores are T3 scheduled tasks created by the
front model with `schedule_task`, bound to the Inbox with
`freshSession: false`. A bound task runs on the bound thread's provider and
model; T3's `schedule_task` has no model field. `freshSession: true` would
clear the Inbox's session on every run, so the rules forbid it for the Inbox.

## Environment links

T3 can link one server to another under **Settings → Labs → Linked
environments**. A child started with `delegate_task` and an `environmentId`
runs on the linked host, for example a Linux GPU server. Links do not chain,
and an `html_render` report is viewable only from the environment that produced
it, so reports are rendered on the Mac from data the child returns.

## The mobile app

The official T3 app is the only interface: it shows the pinned Inbox, the
`html_render` reports, question cards, secret cards and, if enabled, the card
thread.

Push notifications need T3 Connect: the Mac and the phone signed in to the same
T3 account, **Publish agent activity** turned on for the Mac, and device
notifications allowed on the phone. Pushes cover thread approvals, questions,
completed turns and failures. Chatting does not need T3 Connect; the phone can
reach the Mac directly over your network or tailnet after pairing.

## The one internal interface

The card job uses T3's local WebSocket orchestration RPC, which is not a
documented interface, for two things. Before it sends a card, it puts the card
thread in Plan mode: T3's apps no longer have a switch for it, and a message
typed in that thread turns it off. And when a decision is settled elsewhere (you typed the
answer in the Inbox, or it expired) while its card is still waiting in the card
thread, `pa relay cards` dismisses the card's pending question, or answers it
with "handled elsewhere", so the next card can appear.

For both it:

1. reads the running server's port from `<T3 home>/userdata/server-runtime.json`
   and refuses anything but a loopback address;
2. issues a session with `t3 auth session issue --scope orchestration:read
   --scope orchestration:operate --ttl 1m`, keeps the token in memory only and
   never logs it;
3. makes the calls it needs over `ws://127.0.0.1:<port>/ws`;
4. revokes the session with `t3 auth session revoke`.

If a T3 update changes this interface, the card job reports an error and the
next card waits; answering in the Inbox keeps working. A documented command to
set Plan mode and to dismiss a pending question would remove this dependency.

`pa doctor` reads `workflowsEnabled`, `continueThreadsAfterServerUpdate` and
provider instance names, never provider configuration. Before T3 0.1.16,
`linkedEnvironmentsEnabled` controls links. From 0.1.16, only managed policy
can disable them: `limits.linkedEnvironments: false` or, if that limit is absent,
`settings.linkedEnvironmentsEnabled` locked to `false`. The server version takes
precedence over the CLI version. If a required input cannot be read, `--require X`
reports `X-unknown` rather than `X-disabled`.

## Gaps worked around

| Gap in the tested version | Workaround here |
|---|---|
| Workflow `ask` does not push to the phone | Post decisions to the Inbox; ask there or in the card thread |
| `schedule_task` has no provider or model field | Bind schedules to the Inbox, which has the model you chose |
| No command to dismiss a pending question | Local RPC for card cleanup, as above |
| No pin command | You pin the Inbox once in the app |

The project reports missing T3 pieces through T3's own issue and discussion
channels, following its contribution rules, rather than patching T3.
