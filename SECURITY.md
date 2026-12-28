# Security

Orderfield is a local CLI and an Agent Skill. It is a contract between processes of the same user. It is not a sandbox.

## Supported versions

The latest tag receives repairs. Older tags do not. An open field from 1.x moves with `of start --migrate`.

## What it reads and stores

- `of start` and `of resume` read the session records that Claude, Codex, Grok, agy and OpenCode keep in your home directory. They use only the sessions that started in this project, or that name its path.
- They store copies in `.orderfield/trail/` and `.orderfield/sources/chat.md`, also after the harness deletes its own.
- The directory `.orderfield/` has mode 0700, and Git ignores it. A closed request goes to `.orderfield/done/`.
- Known forms of secrets are removed from these copies: keys, tokens, passwords, private keys. An unknown form stays. E-mail addresses and telephone numbers stay, because they can be part of the request.
- The request and the proof commands are stored as they are. Read a secret from the environment, not from the command.
- You can delete `.orderfield/trail` and `.orderfield/done` at any time.
- Nothing leaves the machine, except a report that you approve in `of issue`, and what the agent CLIs send to their own services.

## In scope

Report it if a crafted input, or the install path, can do one of these on a machine that uses `of` as intended:

- run a command that the user or the leader did not give
- start a child with more permissions than its files and its check
- put a secret, or the words of a different project, in a file or in an issue
- close a request without its proofs
- install files that do not match the SHA-256 of the release

## Out of scope

- A process of the same user that edits `.orderfield/` or the project. `of` restores a changed `ORDER.md`, but it cannot stop a process with your permissions.
- Defects of the agent CLIs, of Python, or of GitHub Actions.
- A project that you clone with a `.orderfield/` directory in it. Look at it before an agent continues it, because `of close` runs the commands that are stored there.

## How to report

Use a private [GitHub Security Advisory](https://github.com/pedroknigge/orderfield/security/advisories/new). Do not open a public issue, and do not use `of issue`.

Give the version, what an attacker can do, and the commands that show it. Do not include tokens or private transcripts. There is no bounty and no promised response time.
