# Configuration

Everything about your agent is set in one file, `profile.toml`, in
`$PA_CONFIG_DIR` (default `~/.config/personal-agent/`). `pa init` creates it
from the commented example in [examples/profile.toml](../examples/profile.toml)
if you have none, and stops so you can review it (`--yes` continues with the
example's values). `pa init --profile PATH` reads another file. Every key is
optional; a missing key keeps its default.

After changing it:

- `pa init --update` renders the Inbox rules, the Claude Code settings and the
  hooks again;
- `pa init` also applies module and service changes.

Neither command resets memory. Both [move the old Open tasks section](context-and-memory.md#upgrading-from-v01)
from `MEMORY.md` to `private/tasks.md` if the latter is missing. They leave
existing task lists and `knowledge/` notes intact. An update replaces hand edits
to generated files but keeps the previous text in the workspace's git history.

## Example

```toml
[agent]
name = "PA"
language = "English"
reply_max_lines = 8

[workspace]
inbox = "~/personal-agent/inbox"

[models.front]
provider = "claudeAgent"
model = "claude-opus-5-5"
effort = "high"

[models.worker]
provider = "codex"
model = "gpt-6-astra"
effort = "high"

[autonomy]
level = "ask"
notes = ["Never send email without showing me the draft."]

[modules]
sweep = true
brief = true
```

## `[agent]`

| Key | Default | Meaning |
|---|---|---|
| `name` | `"PA"` | The agent's name, used in its rules and in thread titles (`PA Inbox`) |
| `language` | `"English"` | The language of every reply to you, in plain words: `"English"`, `"Simplified Chinese"`, `"German"`. For a language not written in Latin script, a Claude Code hook sends a reply in the wrong script back once for a rewrite |
| `reply_max_lines` | `8` | Longest normal reply, in lines (1 to 50). Longer detail goes into a report |

## `[workspace]`

| Key | Default | Meaning |
|---|---|---|
| `inbox` | `"~/personal-agent/inbox"` | The private git folder with the rules, the memory and the Claude Code hooks; registered as a T3 project |
| `cards` | `""` | Folder of the card thread, used only with `[modules] cards`. Empty: a `cards` folder next to the Inbox folder |

Keep the Inbox workspace private. It holds what the agent knows about you; do
not push it to a public remote.

## `[t3]`

| Key | Default | Meaning |
|---|---|---|
| `bin` | `""` | The `t3` command. Empty: `$T3_BIN`, then `t3` on `PATH`, then `~/.local/bin/t3` |
| `base_dir` | `""` | T3's data directory, passed to `t3` as `--base-dir`. Empty: T3's default (`$T3CODE_HOME`, else `~/.t3`) |

## `[models.front]` and `[models.worker]`

`front` is the model you talk to in the Inbox thread. `worker` runs the
background agents the front model starts with `delegate_task`, and the card
thread.

| Key | Default (front / worker) | Meaning |
|---|---|---|
| `provider` | `"claudeAgent"` / `"codex"` | A T3 provider instance ID. The built-in ones are `claudeAgent` (Claude Code) and `codex`; custom instances you added in T3 work too |
| `model` | `"claude-opus-5-5"` / `"gpt-6-astra"` | The model slug, as T3 lists it for that instance |
| `effort` | `"high"` / `"high"` | Reasoning effort, passed as `reasoningEffort` to instances whose ID starts with `codex` and as `effort` to all others. `""` keeps the model's default; use `""` for providers without an effort option |

Set `provider` and `model` together, or neither. The rules and hooks are
written for Claude Code as the front model. A strong model at the front and a
cheaper one for workers keeps a never-ending conversation affordable.

Workflows do not run in a thread you chose, so a workflow that starts agent
steps can take its model from a separate route registry
(`$PA_CONFIG_DIR/routes.json`), which maps a role (`chores` for chore
workflows, `reporting` for report and checkpoint threads) to a host, provider
instance and model. The two included workflows start no agent steps and do not
read it. `pa routes show|check|set` reads and changes it, for example
`pa routes set chores --host local --instance codex --model gpt-6-astra`.
`set` refuses an instance the host does not have, `check` should print `ok`
after every change,
and every change is logged to `$PA_STATE_DIR/routes.log.jsonl`. There is no
automatic fallback between routes: a route that is rate-limited or exhausted
stops the run and is reported.

## `[autonomy]`

| Key | Default | Meaning |
|---|---|---|
| `level` | `"ask"` | `ask` or `trusted`; see [trust-model.md](trust-model.md#autonomy-levels) |
| `notes` | `[]` | Your own standing rules, one string each, appended to the rules word for word |

In short: with `ask`, the agent asks before spending money, sending messages
as you, deleting data the task did not create, or signing in to new accounts.
With `trusted`, it acts when a request clearly calls for it and reports what it
did.

## `[modules]`

All modules are off by default. Turn one on and run `pa init`.

| Key | What it adds |
|---|---|
| `cards` | A card thread that shows open decisions as tappable cards, and a LaunchAgent that runs `pa relay cards` every 30 seconds |
| `sweep` | A LaunchAgent that runs `pa sweep` every five minutes and reports new problems to the Inbox |
| `brief` | A daily brief: the agent schedules a morning summary in the Inbox thread (08:00 unless you name another time) |

## `[plugins]`

| Key | Default | Meaning |
|---|---|---|
| `catalog` | `"https://github.com/reed-yang/personal-agent-plugins"` | Git URL or local repository where `pa plugin add NAME` finds [plugins](plugins.md), one folder each |

## `[services]`

| Key | Default | Meaning |
|---|---|---|
| `label_prefix` | `"local.personal-agent"` | Prefix of the LaunchAgent labels: `<prefix>.sweep` and `<prefix>.cards`. Letters, digits, dots and hyphens |

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `PA_CONFIG_DIR` | `~/.config/personal-agent` | Profile and the add-on's configuration files |
| `PA_STATE_DIR` | `~/.local/state/personal-agent` | Ledgers, sweep state, heartbeat, logs |
| `T3_BIN` | unset | Path of the `t3` command when `[t3] bin` is empty |
| `T3CODE_HOME` | unset | T3's data directory when `[t3] base_dir` is empty |

## Files the add-on writes

In `$PA_CONFIG_DIR`:

| File | Written by | Contents |
|---|---|---|
| `profile.toml` | You (`pa init` creates it) | This page |
| `inbox.json` | `pa init` | Project ID, thread ID and folder of the Inbox |
| `cards.json` | `pa init`, with `cards` on | Project ID, thread ID, environment ID and folder of the card thread |
| `projects.json` | `pa projects set` | Cache of T3 project IDs and folders for the sweep and the brief |
| `routes.json` | `pa routes set` | Route registry |
| `hosts.json` | You, optional | Hosts for `pa doctor [host]`, `pa sweep --host` and `pa routes`; without it only `local` is known. Each entry: `ssh` (`"local"` or an ssh destination), and optionally `shell` (`zsh`), `environmentId`, `port` (the one the running server recorded, else `3773`) and `t3Home` (`~/.t3`; for `local`, `$T3CODE_HOME` first) |
| `expected-runs.json` | You, optional | Scheduled runs the sweep checks for a receipt, for example `[{"id": "daily-brief", "time": "08:00", "since": "2026-01-01T00:00:00Z"}]`; optional `graceMinutes` (30). `pa brief --due HH:MM` writes the `daily-brief` receipts |
| `sweep.json` | You, optional | `{"stallMinutes": {"default": 120, "<workflow>": ...}}`: how long a workflow run may go without progress before the sweep reports it |

`pa doctor [host]` reads `<t3Home>/userdata/settings.json` on that host. A missing
file uses T3's defaults. An unreadable or invalid file makes features that depend
on it `unknown` (`null` in JSON). The sweep and brief skip workflow reads only
when `workflows_enabled` is `false`.

In `$PA_STATE_DIR`: the relay ledger and report pages (`relay/`), the sweep's state
(`sweep/`) and `heartbeat.json`, run receipts (`receipts/`), brief pages
(`brief/`), installed plugins (`plugins/`) and their files (`plugin-data/`), `routes.log.jsonl`, `replies.log` and the LaunchAgent logs
(`logs/`). None of these hold secrets, apart from what a plugin puts in its own
folder; the add-on never stores provider credentials or T3 tokens.
