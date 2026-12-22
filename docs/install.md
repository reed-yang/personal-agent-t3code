# Install

This guide takes you from a Mac with T3 Code to a pinned Inbox thread on your
phone that answers you. The core needs no GPU, no second machine and no system
permissions beyond what T3 already has.

## Requirements

- **An always-on Mac** running T3 Code, with automatic sleep turned off in
  System Settings. The agent works only while the Mac and its T3 service are up.
- **The T3 mobile app** on your phone. Tested on iOS.
- **A provider login on the Mac:** Claude Code or Codex, signed in and shown as
  ready in T3. Claude Code is recommended for the front model, because the
  memory hooks run only in Claude Code. With Codex as the front model, the
  rules and files work without automatic snapshots, size warnings or a list
  of open tasks after compaction.
- **[uv](https://docs.astral.sh/uv/)** to install the `pa` command.
- **git**, for the memory snapshots. `pa init` gives the Inbox workspace a
  local identity (`Personal Agent <pa@localhost>`) if it has none.

Tested with T3 Code `0.1.14-nightly.20261203.5637`. Check yours with
`t3 --version`. If `t3` is not on your `PATH`, set `T3_BIN` to its full path.

The default profile uses Claude Code (`claudeAgent`) for the conversation and
Codex (`codex`) for background agents. If you have only one of them, or use a
custom provider instance, set `[models.front]` and `[models.worker]` when
`pa init` stops for you to review the profile in step 4 (the profile is a copy
of [examples/profile.toml](../examples/profile.toml)).

## 1. Start the T3 service and choose remote access

```sh
t3 up
```

`t3 up` sets up the T3 background service and asks how your phone should reach
the Mac:

- **T3 Connect** signs the Mac in to your T3 account. It gives remote access
  from anywhere and is required for push notifications.
- **LAN and tailnet** (`t3 up --lan`) lets devices on your network or tailnet
  connect directly. Anyone there can reach the port; a pairing code is the only
  lock.

You can change this later with `t3 up --connect`, `t3 up --no-lan` and so on;
`t3 status` shows the current settings.

## 2. Pair your phone

```sh
t3 pair
```

`t3 pair` prints a QR code. Scan it with the T3 app. If the phone and the Mac
are on the same tailnet, `t3 pair --tailscale` publishes the server over
Tailscale Serve HTTPS and pairs through the tailnet address.

Check that the phone shows the Mac's projects and that you can open a thread.

## 3. Install the add-on

```sh
uv tool install git+https://github.com/reed-yang/personal-agent-t3code
pa --help
```

This installs the `pa` command into uv's tool directory (usually
`~/.local/bin`). To upgrade later:
`uv tool upgrade personal-agent-t3code`.

## 4. Create the Inbox

```sh
pa init
```

The first run writes `$PA_CONFIG_DIR/profile.toml` (default
`~/.config/personal-agent/profile.toml`) from the commented example and stops.
Review it (agent name, reply language, models, autonomy level and modules),
then run `pa init` again. `pa init --yes` skips the stop and continues with the
example's values.

With a profile in place, `pa init`:

1. creates the Inbox workspace (`[workspace] inbox`, default
   `~/personal-agent/inbox`) as a git repository with the rules (`AGENTS.md`
   and `CLAUDE.md`), the Claude Code settings and hooks, a shared `MEMORY.md`,
   `knowledge/README.md` and the front model's `private/tasks.md`, and commits them;
2. registers the workspace as a T3 project with `t3 project add`;
3. starts the thread "PA Inbox" with `t3 thread start` on the front model,
   with a one-time `PA-SETUP v1` welcome as its first message, and records the
   thread in `$PA_CONFIG_DIR/inbox.json` (a thread already recorded there is
   kept);
4. sets up the optional modules you turned on (all are off by default);
5. prints the next steps.

The defaults are Claude Code for the front model and Codex for background
agents. To change anything, edit `profile.toml` and run `pa init --update`
(rules, settings and hooks) or `pa init` (also modules and services). Both
commands [move v0.1 open tasks](context-and-memory.md#upgrading-from-v01)
without replacing an existing `private/tasks.md`. Add `--dry-run` to preview
the changes. See [configuration.md](configuration.md) for every setting,
and `pa init --help` for its options.

## 5. Pin the thread and say hello

Open the T3 app, find the thread "PA Inbox" (`<name> Inbox` if you changed
`[agent] name`) and pin it from the thread's menu. Pinning keeps it at the top of the list; T3 has no CLI
command for it.

Send a first message, for example "Remember that I prefer short answers." Then
ask "What do you remember about me?" The answer should quote your preference
and say that you said it. On the Mac, `git -C <inbox workspace> log --oneline`
shows a `memory: snapshot` commit.

Then try a background task: "Find the three largest folders in my home
directory." The agent should reply in one line that it started a background
agent, and report the result in the same thread when it finishes.

## 6. Check the setup

```sh
pa doctor
```

`pa doctor` is read-only. It prints the server and CLI versions, the status of
Workflows and linked environments, and any problems. `pa doctor --json` adds
the environment ID and provider instance names. Add `--require workflows` or
`--require linked-environments` to report `off` or `unknown` as a problem.

## 7. Push notifications (optional)

Chatting works without push: open the app and the thread is there. To get a
notification when the agent replies, asks or fails while the app is closed:

1. Sign the Mac in to T3 Connect: `t3 up --connect` (or `t3 connect`).
2. Sign the phone's T3 app in to the same T3 account.
3. On the Mac, turn on **Publish agent activity** for this machine in T3's
   connection settings.
4. On the phone, turn on device notifications in the T3 app and allow
   notifications for it in the system settings.

Pushes cover thread approvals, questions, completed turns and failures. A
workflow `ask` does not push by itself in the tested version; decisions reach
you through the Inbox instead.

## 8. Optional modules

Turn modules on in `[modules]` of `profile.toml` and run `pa init` again.

**Health sweep** (`sweep`). Installs a per-user LaunchAgent that runs
`pa sweep` every five minutes. To see what it would report without sending
anything: `pa sweep --json --no-alert`.

**Daily brief** (`brief`). The agent creates a T3 scheduled task bound to the
Inbox, daily at 08:00, with `freshSession: false`. To use another time, tell it
in the Inbox ("move my brief to 7:30"). The agent schedules it while handling
the `PA-SETUP v1` welcome; if you turn the module on after the Inbox thread
exists, run `pa init` and then ask in the Inbox: "Set up the daily brief."
To preview: `pa brief --json`. For the
sweep to report a brief that did not run, list it in
[`expected-runs.json`](configuration.md#files-the-add-on-writes).

**Confirmation cards** (`cards`). Starts a second thread, the card thread, in
the `[workspace] cards` folder on the worker model, and installs a per-user
LaunchAgent that runs `pa relay cards` every 30 seconds. Switch the card thread
to Plan mode once in the app; Plan mode gives the agent a blocking question
tool and forbids side effects. Each open workflow decision then appears there
as a tappable card. Keep the card thread visible, or pin it next to the
Inbox.

**Workflows.** Turn on **Settings → Labs → Workflows** in T3, then copy the
workflow files from a clone of this repository into the `workflows/` folder of
your T3 home (`~/.t3/workflows/`, or `<[t3] base_dir>/workflows/`):

```sh
git clone https://github.com/reed-yang/personal-agent-t3code
cp personal-agent-t3code/workflows/pa-ask.ts personal-agent-t3code/workflows/relay-toy.ts ~/.t3/workflows/
```

Start `relay-toy` to test the whole decision path: a card or a question in the
Inbox, your answer, and the workflow acting on it once. Its input needs the
Inbox thread ID that `pa init` recorded in `$PA_CONFIG_DIR/inbox.json`:

```sh
t3 workflow start relay-toy --key relay-test-1 --input '{"question": "Continue the test run?", "timeoutMinutes": 30, "sink": "inbox", "inboxThreadId": "<threadId from inbox.json>"}'
```

If the T3 server cannot find `t3` on its own `PATH`, add `"t3Bin": "<full path
of t3>"` to the input.

**Linked hosts.** Link the other machine in T3. From T3 0.1.16, links are on
unless a managed policy disables them. On earlier versions, first turn on
**Settings → Labs → Linked environments**. The front model finds linked hosts
with `t3_environment_links`. Worker recipes for linked hosts are on the
[roadmap](roadmap.md).

## Uninstall

1. Stop the add-on's LaunchAgents, whose labels start with
   `[services] label_prefix`: for each one, run
   `launchctl bootout gui/$(id -u)/<label>` and delete its plist from
   `~/Library/LaunchAgents/`.
2. Delete the daily brief's scheduled task in T3 if you created one.
3. `uv tool uninstall personal-agent-t3code`.
4. Archive the Inbox thread (and the card thread, if you used cards) in the
   app. Keep or delete the Inbox workspace, `$PA_CONFIG_DIR` and
   `$PA_STATE_DIR`; they hold your memory and history.

## Troubleshooting

| Symptom | Check |
|---|---|
| `pa init` cannot find `t3` | Set `[t3] bin` in the profile, or `T3_BIN`, to the full path |
| `pa init` reports a profile error | It names the key; see [configuration.md](configuration.md) |
| `pa init` reports a `t3 thread show` error | The recorded Inbox stays in place. Check server access before retrying. |
| The phone does not show the Mac | Run `t3 status`; re-run `t3 pair`; confirm the phone can reach the Mac's network or tailnet |
| `t3` commands fail with HTTP 401 | Compare `t3 --version` with the running server's version in `pa doctor`; a newer CLI talking to an older server can fail this way |
| No memory commits | The hooks need Claude Code as the front model; run `pa init` again to restore the hooks and the workspace's git identity |
| No push notifications | Walk through step 7; check the phone's notification settings |
| A decision never shows up | `pa relay status --json`; `pa doctor --require workflows` |
