# AI Context: MyVideoExplorer

> **CRITICAL RULE**: NEVER run `git add` or `git commit`.

Follow the project overview and implementation conventions in [`doc/quick-context.agent.md`](../doc/quick-context.agent.md); consult it instead of duplicating architecture and package details here.

## Non-negotiable

- Never run `git add` or `git commit`.
- Imports belong at module top level; no conditional imports. Use `utils/file_utils.py` for shared path normalization and `/` separators on every OS.
- Keep widgets decoupled; communicate through app signals/controllers rather than directly manipulating peer widgets.

