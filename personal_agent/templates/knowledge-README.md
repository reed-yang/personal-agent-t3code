# Knowledge

One Markdown file per topic (`mail.md`, `calendar.md`, `home-network.md`, ...),
each listed with one line in the `## Topic index` of `../MEMORY.md`.

Each entry says what works, what fails and why, where it came from (the
owner, verified by a task, or inferred) and the date it was checked. Never
store passwords, tokens or one-time codes here.

The agent edits these files; a Stop hook commits them to this folder's git
after every turn. Deleting an entry removes it from future turns, not from git
history, the conversation or backups.
