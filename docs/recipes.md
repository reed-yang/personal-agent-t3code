# Recipes

A recipe teaches the agent to do something new, or makes it run somewhere new,
without changing the core. This page explains how to write each kind and what
evidence a contribution needs. The general rules for pull requests are in
[CONTRIBUTING.md](../CONTRIBUTING.md).

Every recipe, whatever its kind, states:

- **what it produces**, with a sample of the output as it appears on the phone;
- **what it needs**: T3 version and features (for example Workflows), provider,
  macOS permissions, accounts, network access;
- **what it costs**: model calls per run, paid APIs, anything that spends;
- **how to turn it off and remove it**, including any schedule or LaunchAgent;
- **how it was tested**, with a test that runs without a model wherever
  possible.

All sample data is synthetic: `example.com` addresses, made-up names, the host
name `home-mac`, IDs such as `00000000-0000-4000-8000-000000000001`. Never
submit your own `MEMORY.md`, knowledge files, transcripts, screenshots of real
accounts, tokens or thread IDs.

## A chore

A chore is recurring work on the Mac: a monitor, a preparation step or an
errand. The shape that works:

1. **Input**: a config file with the chore's settings, read in a recorded
   workflow step so a resumed run keeps the same input.
2. **Plan**: the exact checks this run will make (the required set).
3. **Collect**: read-only first. Prefer an API that answers the question, then
   a browser in a fresh tab. On a 403, a challenge or a login loop, stop that
   channel and record why; never import personal cookies or try to get past an
   access control.
4. **Result**: per channel, counts of `required`, `verified` and `blocked`, with
   `verified + blocked = required`. "Nothing found" is allowed only when every
   required check was verified.
5. **Report**: one versioned message to the Inbox, claimed in the workflow
   store first so a resumed run does not send twice. If the chore needs a
   decision, it is a checkpoint (`PA-CHECKPOINT v1`) through the relay.

Outward actions (send, book, pay, delete) are not part of a chore's run. A
chore prepares the exact object and asks.

**Evidence:** an offline fake for every external source; zero-model tests for
the normal case, a blocked channel, a rate limit and a duplicate trigger; the
schedule and how to remove it.

## A plugin

A plugin adds a command, a skill, or both, and lives outside this repository.
[plugins.md](plugins.md) describes the format, and
[personal-agent-plugins](https://github.com/reed-yang/personal-agent-plugins)
is the catalog, with `video` as an example. Propose a plugin there, or keep
it in a repository of your own.

A skill is a short instruction file that teaches the agent one task, for
example "turn a background agent's result into a phone-sized report" or
"triage new mail into three groups". A good skill says when it applies, what tools and permissions it needs, what
it must never do, when to stop and ask, and how the agent checks that it
worked. It names hosts, providers and models through the profile or T3's own
discovery (`t3_environment_links`), never by hard-coded IDs. If it changes
files or settings, it says how to undo the change.

**Evidence:** offline tests for the command; a synthetic conversation showing
the request, the agent's reply and the result; everything it touches in
`needs`; the T3 and provider versions you used.

## A workflow

T3 workflows are TypeScript files in the T3 home's `workflows/` folder, run by
T3's workflow engine with journaled steps. Start from `workflows/relay-toy.ts`
or `workflows/pa-ask.ts`:

- take the `t3` binary, base directory, Inbox thread and output sink from the
  payload, with a `file` sink for tests;
- give every message to the Inbox a version and claim it in the workflow store
  (`pa/<module>/<run>/...`) before sending;
- put decisions through the relay as `PA-CHECKPOINT v1` records with choices, a
  recommendation, a default and a deadline;
- bump the workflow's `version` when you change a recorded step's name, order
  or schema;
- read models from the route registry, never from hard-coded instance names.

**Evidence:** a zero-model test, either with T3's workflow grader and scripted
agents or against an isolated T3 server (`host/macos/iso-t3.sh` and
`tests/iso/`), covering a restart while waiting and a duplicate answer.

## A research campaign template

A campaign template registers a question before anything runs. It contains:

- the question and your hypotheses;
- the permitted changes (what the worker may vary) and the fixed parts;
- the metric, the data split, and the noise plan (how the noise floor is
  measured);
- the budget per stage and in total, and the stop rules;
- the worker interface: how a trial is launched, how its status and results
  are read, and the verifier script that checks the evidence.

The verifier is fixed when the campaign is registered; a trial that does not
pass it does not advance. A result within the noise is inconclusive.

Research campaigns are [coming](roadmap.md). Until the module ships,
contribute templates as proposals in an issue: a toy question on synthetic
data, a verifier that accepts one sample and rejects another, and the report
you would want on your phone.

**Evidence:** a toy campaign that runs on a laptop without a GPU, with known
answers; pass and reject examples for the verifier.

## A host recipe

A host recipe is a tested setup for a machine or network that the docs do not
cover yet: another macOS version, a Linux worker linked to the Mac, a different
way for the phone to reach the server. Write it as a page in `docs/hosts/`,
with any scripts under `host/<os>/`.

It states the OS, T3 version, provider and model, how the phone connects, and
what happened at each step: first reply, a background report, a restart of
the host, and turning the recipe off. Show permission changes explicitly;
never grant permissions or approve prompts on the user's behalf in a script.

**Evidence:** the steps you ran on that host and their results, with
synthetic names. "It should work" is a request, not a recipe; send it as an
issue.

## A memory or knowledge layout

A layout is an empty template for a topic file in `knowledge/`, for example
mail, calendar, travel accounts or home devices. It has the fields the agent
should fill in: the route (where the data is and how to reach it), what works,
what fails and why, the source (said by you, verified, inferred) and the date
checked. It never has fields for passwords, tokens or codes.

Put it in `examples/memory/knowledge/<topic>.md`, with a matching index line
for `MEMORY.md`. Installing a layout must never overwrite an existing file.

**Evidence:** a synthetic conversation in which the agent fills in the layout,
corrects one entry and forgets another.

## What happens after you open a pull request

A maintainer reviews the recipe against this page, runs its tests, and may
ask for a change in scope or evidence. Recipes that spend money, act outward or
need broad permissions get the closest review.
