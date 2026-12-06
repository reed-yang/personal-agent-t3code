# Motivation

Personal agents are now a product category: hosted assistants that book,
remind, follow up and report back. This project starts from a different
premise. Your personal agent should run on a computer you own, use the agent
tools you already use, and be fully usable from your phone.

## The agent should run where your work already is

A hosted agent works on the vendor's machine: its own VM, its own browser, its
own storage. It does not have your logged-in sessions. It cannot open the
mailbox already synced on your Mac, the repository with your uncommitted work,
or the GPU server you run experiments on. When a website blocks the vendor's
browser, the task stops.

An always-on Mac at home already has all of that. It is signed in to your
accounts, holds your files and repositories, and can reach your other
machines. An agent that runs there uses those sessions instead of rebuilding
them, and you decide which models and providers it uses and what leaves the
machine. The same agent can triage your mail, prepare a trip and start a
nightly experiment on a linked GPU host, because all three are programs on
machines you own.

## T3 Code is the right base

T3 Code is a desktop, web and phone front end for coding agents such as Claude
Code and Codex, and it has grown into a runtime for them. Its threads are
durable and can be read back. Models inside a thread can call T3's own MCP
tools: start child agents with `delegate_task` and be woken when they finish,
message other threads, schedule tasks, render HTML reports inline and ask for a
secret through a private card. Workflows run multi-step jobs as journaled code,
with agent steps on any linked machine and durable waits for a human answer.
Scheduled tasks survive restarts. One T3 server links to others, so a Mac can
send work to a Linux GPU host. The T3 phone app already shows threads,
reports, approval cards and question cards, with push notifications.

That is most of a personal-agent runtime. This project adds the rest: one
conversation as the entry point, a memory, rules for when to ask and when not
to, protocols for research and chores, and health checks. It is an add-on to
stock T3 Code, not a fork. It follows upstream releases, works with the
official phone app, and can use any provider T3 supports.

## You can only chat

The design assumes one operating condition: you talk to the agent from a
phone, and that is all you do. You cannot read a terminal or a log, click a
dialog on the Mac, or copy a code from one app to another. Anything that would
normally become a manual step is the agent's job.

So the agent works through tool, device and setup problems itself, in a fixed
order: retry once with a reason, try another tool or source, try another
environment with the same or lower privilege, install what it needs in user
space, and only then pause safely with a one-line statement of the impact. A
health sweep looks for missed schedules, stalled runs and unanswered
decisions, without a model. You are asked only for what needs you: a sign-in
or second factor, a payment or anything irreversible, and decisions that
change direction or state a conclusion. Each arrives as one tappable card with
a recommendation. Credentials go through T3's private secret card, never
through the chat.

## One conversation, many agents

You do not manage sessions. One pinned thread never ends, and it is the whole
interface. A strong model reads every message. It answers a small request
itself, in a few lines. Anything larger, such as a code change, a research
stage or a long browsing task, it hands to background agents with
`delegate_task`, tells you in one line what it started, and reports in the
same thread when they finish: the result, not the process. Details come as a
report sized for a phone screen. Each morning a brief lists what ran
overnight, what is waiting for you, and the state of the system.

The conversation is cheap enough to keep forever: tool output is bounded,
unused context is switched off, cheaper models do the bulk work in child
threads, and anything that must survive a context compaction lives on disk.
[context-and-memory.md](context-and-memory.md) has the details.

## Memory you can read

What the agent knows about you is a Markdown file: facts you told it, standing
instructions, open tasks, and an index of topic files. Each topic file records
what it learned about your machine, for example which mail account syncs where,
how to sign in to a site, and which route failed and why, with the date it was
checked. The memory is loaded on every turn and committed to git after every
turn. You can ask what it remembers and where each item came from, correct it,
or tell it to forget something, all in chat. Only your own words set
preferences; what a background agent reports is recorded as evidence about
routes, not as a fact about you. Nothing sits in an opaque vector store, and
every change can be inspected or reverted.

## Three kinds of work

**Everyday chores.** Monitoring, preparation and errands on the always-on Mac:
a daily price check, mail triage, calendar work, forwarding the macOS alerts
that matter. A chore that could not check everything says what it checked and
what it could not, instead of reporting "nothing found". Ready-made chores are
coming; today the agent runs errands you ask for and schedules recurring ones
as T3 scheduled tasks.

**Human-guided auto-research.** Not a loop that runs until it declares success.
You give the question, your hypotheses and a budget. A T3 workflow runs each
stage on a linked GPU or CPU host, a fixed verifier script checks the
evidence, results are compared against a measured noise floor, and a short
visual report reaches your phone at each checkpoint. You continue, revise or
stop, or give a standing budget within which the agent decides. A result
within the noise is reported as inconclusive, never as a win. This module is
coming in a later release.

**Large coding projects.** Coding, from a failing test to a multi-week
feature, goes to T3 coding agents on branches and worktrees of your
repositories on the always-on Mac, so the work continues while your laptop is
closed. Review and merge decisions come back to the same conversation.

## It improves itself through chat

The agent's rules and code live in git. When you want it to work differently,
you say so in the conversation. It sends a coding agent to its own source,
which makes the change, runs the tests and reinstalls. Every change is a commit
you can review or revert. The next step is for the agent to propose these
changes itself, from the failures and corrections it has recorded. This loop
runs in the deployment this project grew from and is coming to the public
release; in v0.1 the rules are rendered from your profile, and your
preferences change in chat through memory.

## The direction

The goal is a personal agent that is entirely yours: on your hardware, through
your accounts and providers, with a memory you can audit, reachable from one
conversation on your phone, and able to take on anything from a chore to a
month-long research campaign or a large codebase. T3 Code supplies the
runtime; this project supplies the agent.

What ships today and what is coming is in [roadmap.md](roadmap.md).

This is an independent add-on for T3 Code and is not affiliated with, endorsed
by, or maintained by T3 Tools, Inc.
