# Context and memory

The Inbox is one conversation that never ends. Two things make that work: the
context the model re-reads on every turn stays small, and everything that must
outlive the context lives in files on disk.

## Keeping the context small

Every tool call and every line a tool returns stays in the conversation and is
re-read on every later turn. The add-on keeps both small, and keeps the
conversation on track across compactions, as follows.

**One long-lived session with compaction.** The Inbox keeps a single provider
session. When the context fills up, the provider compacts it into a summary
(Claude Code does this at T3's per-instance threshold). Nothing is reset on a
schedule, so the agent never loses the thread of a conversation overnight.

**Compact instructions.** The rules contain a `## Compact Instructions` section
that tells the summarizer what to keep: the latest request and whether it was
answered, open decisions and question cards, dispatched children and what you
expect from them, promises made to you, and corrections you gave that are not
yet in `MEMORY.md`. It also says what to drop: tool output, retries, resolved
errors, child reports already passed on, and machine messages that needed no
action. The summary must state your reply language first.

**A post-compact reminder.** A Claude Code `SessionStart` hook with the
`compact` matcher restates the reply language and length, asks for the result
first and says machine messages are not your requests. For the front model
only, it also shows the current contents of `private/tasks.md`.

**Bounded tool output.** Claude Code's `bashOutputMaxChars` caps command output
(5,000 characters in the template; longer output is saved to a file). The rules
add a budget: at most about three tool calls of the front model's own per
request, commands that print counts, selected fields or `head` rather than
whole files, and a child for anything that needs exploring or long output. A
child's completion already carries its result, so the front model reads the
child thread only when told to.

**Trimmed fixed context.** Whatever is loaded on every call costs on every
call. The workspace's `.claude/settings.json` turns off Claude Code's automatic
memory, which would compete with `MEMORY.md`, and sets the reply language as a
setting (`language`) rather than something the model infers from recent
messages. If your global Claude Code setup loads plugins, skills or tools the
Inbox never uses, switch them off for this workspace too (`enabledPlugins`,
`skillOverrides` set to user-invocable only, `permissions.deny`). Put those
additions in `.claude/settings.local.json`, because `pa init --update`
regenerates `settings.json`. In the deployment this project grew from,
switching off unused tools, skills and plugins cut the first model call of a
turn from about 50k to about 22k input tokens.

**A reply-language check.** When `[agent] language` is not written in Latin
script, a Claude Code `Stop` hook sends a reply that contains none of that
script back once for a rewrite. Workers are exempt. Each checked reply adds one
line of counts, never text, to `$PA_STATE_DIR/replies.log`, so reply length and
language can be followed over time without reading the conversation.

A strong model at the front and cheaper models for children does the rest:
the expensive model reads short messages and short results, and the bulk
reading happens in child threads that end when their task does.

## Memory

### Files

The memory is plain Markdown in the Inbox workspace.

Every session in the workspace loads `MEMORY.md`, including workers. Keep only
what a worker may know in its three sections:

| Section | Contents |
|---|---|
| `## About you` | Facts about you: people, places, accounts by name, preferences |
| `## Standing instructions` | Lasting instructions you gave, with the date |
| `## Topic index` | One line per file in `knowledge/`: the file and when to read it, in the words a request would use |

`private/tasks.md` has one line per dispatched or scheduled task: title, task
ID, state and what you are waiting for. The front model reads it before acting
on a child's result, a scheduled check or the daily brief. It deletes the line
when the task ends. Earlier versions stay in git.

The rules reserve `private/` for the front model. A worker gets only the task
fields its brief names. [Prompt rules do not restrict file access](trust-model.md#memory-and-forgetting).

`knowledge/<topic>.md` holds what the agent learned about routes on your
machine, one topic per file. For example, `mail.md` might say which accounts
exist, where each one is readable and how to get it syncing; `calendar.md`
which calendars are synced. Each entry says what works, what fails and why,
and the date it was checked. Passwords, tokens and codes never go into memory.

Before acting or dispatching, the front model greps the part of a topic file
the index points to (it does not load every file) and names the file in the
child's brief, so no child rediscovers a known route.

### Budget

`MEMORY.md` and `private/tasks.md` each have a 5,000-character budget. After
an Edit, Write or Bash call that names either file, a Claude Code `PostToolUse`
hook asks the front model to shorten it if it exceeds that budget. The hook
neither blocks the call nor truncates the file.

The hooks tell the front model from a worker as follows. The Inbox thread that
`pa init` recorded is the front model. In any other thread the first prompt of
the session decides: a line that starts with `PA-TASK` makes it a worker, and
text that only mentions the marker does not. When T3 continues another thread
with a different provider, the new session starts with the thread's history, so
its role is unknown. Workers and sessions of unknown role get neither task
contents nor size warnings.

### Attribution

Only your own words, or your answers on cards, set facts about you and
standing instructions, and each gets a date. What a child reports in
`Lessons`, what a machine message says, and what the model infers are
evidence about routes, recorded with the date checked, never preferences. A
notification preference ("only tell me when it changes") is a standing
instruction for that topic, not a global mute.

When you state something lasting, the agent saves it in the same turn. When a
task ends, it saves what was learned: facts about you, routes that worked or
failed, corrections, and the child's lessons. It updates or deletes an entry
rather than adding a duplicate.

### Versioning

A Claude Code `Stop` hook commits `MEMORY.md`, `knowledge/` and `private/`
to the workspace's git after every turn that changed them, with the message
`memory: snapshot`. The end of a worker's turn commits nothing. The hook is
silent and never fails the turn. A wrong or lost edit can be found with
`git log -p` and undone with `git revert`. `pa init` gives the workspace a
local git identity (`Personal Agent <pa@localhost>`) if it has none, so the
commit does not depend on your global git settings.

### Upgrading from v0.1

`pa init` and `pa init --update` create `private/tasks.md` only if it is
missing. If `MEMORY.md` has one `## Open tasks` section, setup first commits
any pending edits to `MEMORY.md`. It copies the section, including the heading,
then removes just those bytes from `MEMORY.md`. Without an old section, setup
creates an empty task list. Add `--dry-run` to preview either command.

If the section is ambiguous or both lists exist, setup reports that it skipped
the move and leaves the lists alone. If `MEMORY.md` changes during the copy,
setup keeps the new task file and leaves the changed `MEMORY.md` intact.
In these cases tasks may still be in the shared context. Compare the lists
before removing any remaining task lines from `MEMORY.md`.

### View, edit and forget in chat

Ask "what do you remember about my mail?", "change my report preference to
five lines" or "forget my old address". The agent shows only the matching
entries and where each came from (said by you, verified, or inferred), edits
in place, and says what changed and what did not.

Forgetting removes the entry from the current files. It does not remove it
from the git history of the workspace, from the conversation itself, from T3's
database or from backups. To erase something completely, rewrite the
workspace's git history and delete or archive the thread; see
[trust-model.md](trust-model.md#memory-and-forgetting).

### Recovering context

The agent never asks you to start a new thread or repeat earlier context. When
it needs something that is not in the current context, it reads `MEMORY.md`,
then the topic file, then a bounded slice of the Inbox thread with
`t3_thread_read` (a small `limit` and `maxCharsPerItem`).

## Considered and not adopted

These ideas come from other personal-agent projects and were weighed against
measurements from a long-running Inbox:

- **Daily session resets.** Several agent frameworks reset by default only on
  size or not at all, and a fresh T3 session carries no handoff. The Inbox keeps
  one session, compaction and memory on disk. For the same reason the daily
  brief is bound with `freshSession: false`; `freshSession: true` would erase
  the conversation every morning.
- **Vector memory, transcript search indexes, background reflection and
  user-model services.** No recall failure has been measured that the topic
  index, grep and a bounded thread read do not cover. Markdown in git stays
  readable and reversible.
- **A `NO_REPLY` token for silent turns.** T3 does not filter such tokens.
  Machine events that need no attention should be dropped by the add-on before
  they wake the model.
- **Model heartbeats.** The sweep already checks health without a model.
- **A custom output style.** Another project reported poor prompt-cache reuse
  with one; the language setting and the rules cover the need.

Ideas borrowed, with thanks: per-audience context injection and per-result
output caps (OpenClaw, Hermes Agent), keeping the user's language through
compaction (Hermes Agent, NanoClaw), attribution of memories by source
(Letta, mem0), and memory review in chat (the memory features of mainstream
chat assistants).
