# Plugins

A plugin adds one optional feature: a command, a skill that teaches the agent when and how to use it, or
both. The core stays small, and you install only what you use. The catalog is a separate repository,
[personal-agent-plugins](https://github.com/reed-yang/personal-agent-plugins); any other Git repository
or local folder works the same way.

You can ask the agent for all of this in chat. These are the commands it runs:

| Command | What it does |
|---|---|
| `pa plugin list [--available]` | Installed plugins, or those in the catalog |
| `pa plugin add NAME` | Install from the catalog. `--dry-run` shows what the plugin does and needs, and installs nothing |
| `pa plugin add GIT-URL [--path FOLDER] [--ref REF]` | Install from any Git repository, private ones included |
| `pa plugin add ./FOLDER` | Use a local folder in place, so each edit takes effect at once |
| `pa plugin update NAME` | Fetch, list what changed and print the `git diff` command to read. Switches nothing |
| `pa plugin update NAME --reviewed COMMIT` | Switch to exactly the commit you read. An older commit goes back |
| `pa plugin fork NAME FOLDER` | Copy the version in use to a new Git repository of yours and use that copy from now on |
| `pa plugin remove NAME` | Uninstall. The plugin's data stays, and the output says where |

After `fork`, upstream never changes your copy. Its first commit names the source and commit it came
from, so you or the agent can compare it with upstream later.

A plugin runs with your permissions, and nothing isolates it. `needs` tells you what it uses; it is not
enforced. Installing and updating run no plugin code. See the
[trust model](trust-model.md#plugins).

## Write a plugin

A plugin is a folder with a `pa-plugin.toml`:

```toml
name = "weather"                      # also the command: pa weather
description = "Say whether to take an umbrella."
run = ["uv", "run", "-q", "--frozen", "--no-dev", "--project", "{plugin}", "python", "{plugin}/main.py"]
skills = ["skills/weather"]           # folders with a SKILL.md
needs = ["uv", "network access to api.example.com"]
```

- `run` is the command, as a list without a shell. `{plugin}` is the plugin's folder, and the user's
  arguments follow. Any language works. Leave `run` out for a plugin that is only a skill.
- The command runs as its own process in the caller's directory, with the caller's environment minus
  `pa`'s own Python settings. Keep the plugin's dependencies in its own environment, as `uv` does above.
- Keep files in `$PA_PLUGIN_DATA`. That folder survives updates and removal. An installed version's own
  folder is replaced on update.
- Print one JSON line when an agent reads the output, and return a non-zero exit code on failure.
- `skills` are linked into `.claude/skills` and `.agents/skills` of the Inbox workspace, where Claude Code
  and Codex look for them. The agent and its background agents that start there find them. A plugin
  never replaces a skill of the same name that you put there.
- The Git commit is the version. `pa` refuses a manifest key it does not know, so a plugin that needs a
  newer `pa` is not installed in part.

Schedules, health checks, workflows and settings are not part of the format yet; see the
[roadmap](roadmap.md). If a skill has the agent create a T3 scheduled task, `remove` does not cancel it.

Try it with `pa plugin add ./weather`, then `pa weather`. To share it, publish the repository, or propose
it for the catalog.

## Plugin or `pa improve`?

Use a plugin for a feature: a program with its own dependencies, a skill, something to share. The
experimental [`pa improve`](improve.md) is for a small private script that changes through recorded
corrections, each checked against the same offline cases.
