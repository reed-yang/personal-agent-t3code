# macOS LaunchAgent templates

`pa init` renders these templates into `~/Library/LaunchAgents/` and loads
them with `launchctl bootstrap gui/<uid>`, only for the modules turned on in
the profile:

| Template | Enabled by | Runs | Every |
| --- | --- | --- | --- |
| `sweep.plist.in` | `[modules] sweep = true` | `pa sweep` | 5 minutes |
| `cards.plist.in` | `[modules] cards = true` | `pa relay cards --quiet-idle` | 30 seconds |

A job is loaded only after its thread is recorded: the sweep needs
`inbox.json`, the card relay needs `cards.json`. Both run as the logged-in
user, in the background, with no extra macOS permissions.

## Placeholders

| Placeholder | Value |
| --- | --- |
| `{{label}}` | `<[services] label_prefix>.sweep` or `.cards` (default prefix `local.personal-agent`); also the file name, `<label>.plist` |
| `{{pa}}` | absolute path of the `pa` command that ran `pa init` |
| `{{home}}` | your home directory |
| `{{path}}` | `PATH` for the job: the folders of `pa` and `t3`, `~/.local/bin`, Homebrew and the system folders |
| `{{config_dir}}`, `{{state_dir}}` | `PA_CONFIG_DIR` and `PA_STATE_DIR` as resolved by `pa init` |
| `{{t3_bin}}` | the `t3` command (`[t3] bin`, `$T3_BIN`, `t3` on PATH, or `~/.local/bin/t3`) |
| `{{t3_home}}` | `[t3] base_dir` or `$T3CODE_HOME`; the `T3CODE_HOME` entry is left out when neither is set |
| `{{log_dir}}` | `$PA_STATE_DIR/logs`; each job writes `<job>.log` there |

Values are XML-escaped, and the result is checked with `plistlib` before it
is written.

## Changing or removing a job

Edit the profile and run `pa init` again: a changed file is rewritten and
reloaded, an unchanged one is left alone, and a module switched off has its
job unloaded and its file removed. To stop a job by hand:

```sh
launchctl bootout gui/$(id -u)/local.personal-agent.sweep
rm ~/Library/LaunchAgents/local.personal-agent.sweep.plist
```

`pa init --update` never touches LaunchAgents.
