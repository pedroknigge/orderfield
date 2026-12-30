# Roadmap

The current line is 2.0.6. This page has only work that is not done. Released work is in [CHANGELOG.md](../CHANGELOG.md). The plans of version 1 are in [roadmap-history.md](roadmap-history.md).

Each item needs a decision of the owner before code.

- **Windows.** CI runs a smaller set there. `of loop` needs a POSIX shell.
- **More agent CLIs as children.** Version 1 had adapters for Cursor, Qwen Code and Orca. They can lead work, but they cannot be children now. One class in `harness.py` and one real run are necessary for each.
- **MCP servers in children.** agy and Grok children start the MCP servers of the user. A slow server delays the child. Version 1 used a separate home directory for this.
- **`--files` in codex, grok and agy.** Their permission rules cannot block a write outside `--files`. In a Git repository, `of run` now detects out-of-scope edits after the child exits.
- **The loop on more projects.** It ran to its end on two projects. It was not compared with a fixed number of passes.
- **Signed releases.** The install path has a tag and a SHA-256 check. It has no signature.
- **A pin for `npx skills add`.** That tool has no version argument.
