# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately, not in a public issue, discussion or
pull request.

Use GitHub's private vulnerability reporting: open the repository's
**Security** tab and choose **Report a vulnerability**. This creates a draft
security advisory that only you and the maintainers can see.

Include:

- what an attacker can do, and what they need first (a message in the Inbox,
  access to the network, a local account, a malicious web page the agent
  reads);
- steps to reproduce, with synthetic data;
- the add-on version or commit, the T3 Code version and the provider;
- any fix you suggest.

We aim to acknowledge a report within seven days and to agree on a disclosure
date with you. We credit reporters in the advisory unless you prefer
otherwise.

## Scope

In scope: this repository's code, rules templates, hooks, workflows and
install steps. Examples:

- a way for anything other than your own message or card tap to answer a
  workflow decision, or for one answer to count twice;
- a `pa` command that leaks a token, a credential or memory content to a log,
  a thread or a provider beyond what the docs describe;
- a rules template or hook that makes the agent act outward without asking at
  the `ask` autonomy level;
- unsafe handling of the local T3 session used for card cleanup.

Out of scope here:

- vulnerabilities in T3 Code itself: report them to its maintainers through
  the T3 Code repository's own security policy;
- vulnerabilities in a model provider, Claude Code or Codex: report them to
  that vendor;
- a model choosing to ignore its rules. The rules are instructions, not a
  sandbox ([docs/trust-model.md](docs/trust-model.md)); reports that show a
  practical way to make the agent misbehave are still welcome as issues.

## Supported versions

Only the latest release receives security fixes.
