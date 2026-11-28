# Harness

What the houdini-ai agent runs with. `improve.py` edits this directory (Harness² harnessing-level
recursion); every adoption is a git commit, so `git log harness/` shows each change and its reason.

| path | component | in context |
|---|---|---|
| `instructions.md` | role, procedure, rules | ALWAYS ON (MCP instructions) |
| `skills/<name>.md` | workflow with `name:` + `trigger:` frontmatter | index always on; body on demand via `houdini_skill` |
| `hints.jsonl` | `{"pattern": regex, "hint": text, "evidence": text}` | appended to a tool result whose text matches (tool-loop lever) |
| `library/experience.jsonl` | `{"cue","lesson","evidence","confidence","date","run"}` | read on demand via `houdini_lessons`; appended by the agent via `houdini_record_lesson` and by `improve.py` |

Instructions and the skill index are read when the MCP server starts; skills, hints and lessons on
every call.
