"""Headless Claude calls through the Claude Code CLI (`claude -p`), used by the knowledge
builder and the harness improver. Model is Sonnet by policy (see the user's CLAUDE.md:
summarizing and judging are not mechanical lookups, so Haiku is not allowed).

The user's own settings, hooks, plugins and MCP servers are not loaded (`--setting-sources ""`,
`--strict-mcp-config`), so their output styles never leak into generated text.
"""

import json
import os
import shutil
import subprocess

MODEL = os.environ.get("HOUDINI_AI_LLM_MODEL", "sonnet")
CLAUDE = shutil.which("claude") or "claude"


class LLMError(RuntimeError):
    pass


def ask(prompt, system, schema=None, tools="", cwd=None, timeout=1800, add_dirs=()):
    """One fresh headless call. Returns the parsed structured output when `schema` is given,
    else the reply text. `tools` is the --tools list ("" = no tools)."""
    cmd = [CLAUDE, "-p", "--model", MODEL, "--setting-sources", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json", "--system-prompt", system,
           "--tools", tools]
    if tools:
        cmd += ["--permission-mode", "acceptEdits"]
    for d in add_dirs:
        cmd += ["--add-dir", d]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema)]
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, cwd=cwd,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        out = json.loads(p.stdout)
    except ValueError:
        raise LLMError("claude -p exit %s: %s %s" % (p.returncode, p.stdout[-800:], p.stderr[-800:]))
    if out.get("is_error"):
        raise LLMError("claude -p error: %s" % str(out.get("result"))[:800])
    if schema is None:
        return out.get("result", "")
    if out.get("structured_output") is not None:
        return out["structured_output"]
    try:
        return json.loads(out.get("result", ""))
    except ValueError:
        raise LLMError("no structured output: %s" % str(out.get("result"))[:800])
