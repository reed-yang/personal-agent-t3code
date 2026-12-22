# Contributing

Thanks for helping build a personal agent that people run on their own
machines. This project grows through what people teach it to do, so most
contributions are recipes, reports and fixes rather than changes to the core.

## Ways to contribute

- **A recipe**: a chore, a PA skill, a workflow, a research campaign template,
  a host recipe or a memory layout. [docs/recipes.md](docs/recipes.md) explains
  each one and the evidence it needs.
- **A setup report**: you installed it on a machine or network we have not
  tested. Open an issue with your OS, T3 version, provider, what worked and
  what did not.
- **A bug report**: what you did, what you expected, what happened, and the
  output of `pa doctor --json` with anything private removed.
- **A fix**: a bug with a test that fails before your change and passes after.
- **Docs**: a step that confused you, a missing troubleshooting entry, a
  clearer sentence.
- **A request**: a chore or skill you want. Describe the outcome you want on
  your phone.

For anything large, such as a new module or a change to the relay or the rules
template, open an issue first so we can agree on the scope.

## Development setup

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/reed-yang/personal-agent-t3code
cd personal-agent-t3code
uv run --python 3.12 --with pytest pytest
```

The unit tests need no T3 server, no provider and no network. They use
temporary config and state directories; never point them at your real
`$PA_CONFIG_DIR`, `$PA_STATE_DIR` or T3 home.

To run your checkout's `pa`: `uv run --python 3.12 python -m personal_agent --help`.
To install it as your `pa`: `uv tool install --force .` (or `--editable .`).

### Integration tests

The tests in `tests/iso/` run against an isolated T3 server: its own base
directory and HOME, a loopback port, Workflows on, and no provider on `PATH`,
so no thread can reach a model. They are skipped unless `PA_ISO_BASE_DIR` is
set.

```sh
export PA_ISO_BASE_DIR=/tmp/pa-iso-t3 PA_ISO_PORT=3999
host/macos/iso-t3.sh start
mkdir -p "$PA_ISO_BASE_DIR/workflows"
cp workflows/pa-ask.ts workflows/relay-toy.ts "$PA_ISO_BASE_DIR/workflows/"
# Load both definitions before the first test starts a workflow.
host/macos/iso-t3.sh restart
uv run --python 3.12 --with pytest pytest tests/iso -m iso
host/macos/iso-t3.sh stop
```

`iso-t3.sh` refuses to use your real T3 home. Set `T3_BIN` to test against a
specific T3 build.

## No personal data

This is the most important rule for every file in the repository: code,
tests, fixtures, examples, docs, screenshots and commit messages.

- Use synthetic data only: `example.com` addresses, made-up names and
  repositories, the host name `home-mac`, and IDs such as
  `00000000-0000-4000-8000-000000000001`.
- Never commit your `MEMORY.md`, knowledge files, transcripts, real thread,
  project or environment IDs, host names, tailnet addresses, home paths,
  account names, tokens, or screenshots of real accounts.
- Write new fixtures instead of editing real captures. A captured file with
  names replaced still carries timings, structure and details that identify
  you.
- Check your commit author and email before you push; GitHub's `noreply`
  address works.

A pull request that contains personal data is closed, and we ask you to
remove it from your fork's history.

## Code guidelines

- Keep the core small. A new capability is usually a recipe, not a change to
  `personal_agent/`.
- Deterministic work belongs in `pa`, not in prompts: anything that must
  happen exactly once, be checked, or be counted.
- Use documented T3 surfaces: the `t3` CLI with `--json`, MCP tools, workflow
  files and scheduled tasks. Do not import T3's packages, read its database or
  patch it. If you need something T3 lacks, open an issue here; we take it to
  T3's own channels.
- Paths come from `PA_CONFIG_DIR`, `PA_STATE_DIR` and the profile; the `t3`
  binary from `[t3] bin`, `T3_BIN` or `PATH`. Nothing is hard-coded to one
  machine or user.
- A failed read is an error, never an empty result.
- Subcommands register with `@command(name)` from `personal_agent/registry.py`.
- Code, comments and docs are in English. Write plainly: literal words, no
  metaphors or filler.

## Pull request checklist

- [ ] One problem or recipe per pull request.
- [ ] Tests pass: `uv run --python 3.12 --with pytest pytest`.
- [ ] A bug fix includes a test that fails without it.
- [ ] A recipe includes the evidence listed in [docs/recipes.md](docs/recipes.md).
- [ ] No personal data in files, fixtures, screenshots or commit metadata.
- [ ] Docs updated if behavior, commands or settings changed.
- [ ] The description says how you tested it, on which T3 version and
      provider, and which model or tool helped write it, if any.

## Security

Do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
