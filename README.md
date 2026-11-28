# houdini-ai

An MCP server that lets an AI agent (Claude Code or any other MCP client) work inside your **open
Houdini 22 GUI session**, the one you are using, while you watch.

The agent builds node networks, sets parameters, inspects cook results, captures the viewport, searches
the offline Houdini documentation and compiles HDK plugins. Every change is an ordinary Houdini undo step.

## Why use it

**It works in your live scene.** Most Houdini automation runs headless `hython` on a copy of the file.
houdini-ai runs code in the session you already have open, on Houdini's main thread (`hdefereval`), so
you see each node appear and can press Ctrl+Z on any step.

**It does not get in your way.** The bridge never moves the mouse, never types, and never activates a
window. While a request runs, modal dialogs, MPlay flipbooks and save prompts are blocked, so a stray
`hou.ui.displayMessage` cannot freeze your session. Viewport captures use the Scene Viewer flipbook to a
file, not a screen grab.

**The agent checks facts against your install.** Node type names, versions, parameter names, menu tokens
and inputs come from the running session (`houdini_find_types`, `houdini_node_type`), so they include
SideFX Labs and your own HDAs. This replaces guesses from training data. `houdini_inspect` reports
errors, warnings, point and primitive counts, attributes and bounding boxes after each step.

**It can try an idea and undo it.** `houdini_probe` runs a candidate as one undo step, collects evidence
(counts, attributes, errors, cook time) and reverts the scene. The agent can compare two approaches
without leaving changes behind.

**All the documentation is offline.** `houdini_docs` searches the help of your installed Houdini (nodes,
HOM, VEX, hscript, Solaris, PDG), the HDK guide and the HDK sample sources. `houdini_knowledge` gives a
browsable map of the whole 22.0 documentation: 13,280 pages, each summarized and merged into a tree that
ships with this repo.

**It builds native plugins.** `houdini_build_plugin` compiles an HDK C++ project with the same MSVC
toolset that Houdini's `hcustom` selects, generates the `.proto.h` headers, and puts the DLL in the
package's `dso` folder. The new node type can then be loaded into the running session.

**It learns from its own work.** The agent saves lessons it has proved (`houdini_record_lesson`), and
later tasks get them back (`houdini_lessons`). Known error messages get a fix hint added to the tool
result. After a session, `improve.py` can review the trajectory and propose changes to the agent's
instructions and skills. This follows the Harness² method (google-research/harness2). Each adopted
change is a git commit that you can read and revert.

**It is small and has no dependencies.** The server and the bridge use only the Python standard library
and Houdini's own modules. There is nothing to `pip install`. The bridge listens only on `127.0.0.1`, on
a random port, and accepts only requests that carry a random per-session token.

## Tools

| Tool | What it does |
|---|---|
| `houdini_sessions` | Lists the open Houdini sessions that have the bridge (pid, version, current .hip). |
| `houdini_exec` | Runs Python with full `hou` access in a session. One call is one undo step. |
| `houdini_inspect` | Node state after a cook: errors, warnings, flags, connections, non-default parms, geometry summary. |
| `houdini_capture` | PNG of the viewport, the network editor or the main window. |
| `houdini_find_types` | Searches the installed node types by name or label. |
| `houdini_node_type` | Full definition of a node type: inputs, outputs, every parm with its name, type, default and menu. |
| `houdini_probe` | Runs code, collects evidence and undoes the change. |
| `houdini_docs` | Keyword search and full pages of the offline help, the HDK guide and the HDK samples. |
| `houdini_knowledge` | Summary tree of the whole documentation, with zoom into any branch. |
| `houdini_skill` | Loads a workflow from `harness/skills/`. |
| `houdini_lessons` / `houdini_record_lesson` | Reads and writes the lesson library. |
| `houdini_build_plugin` | Compiles an HDK C++ plugin into `houdini/dso`. |
| `houdini_image` | Returns an image file from disk, for example a render. |

## Requirements

- Windows 10 or 11.
- Houdini 22.0 (Indie, Core or FX). The bridge goes in `python3.13libs`, the folder for Houdini 22's
  Python 3.13.
- Python 3 on the machine, to run the MCP server (tested with Python 3.13). Only the standard library
  is used.
- An MCP client, for example [Claude Code](https://docs.claude.com/en/docs/claude-code).
- Optional, for `houdini_build_plugin`: Visual Studio 2022 with the C++ workload and its bundled CMake.
  This must be the toolset that `hcustom --output_msvcdir` reports.
- Optional, for `improve.py` and the knowledge-tree builder: the `claude` CLI on `PATH`.

## Installation

### 1. Clone the repository

```powershell
git clone https://github.com/ellipsi2/houdini-ai.git C:/Tools/houdini-ai
```

You can use any folder. The commands below use `C:/Tools/houdini-ai`.

### 2. Install the Houdini package

Copy `houdini_ai.json` to your Houdini packages folder:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\Documents\houdini22.0\packages"
```

```powershell
Copy-Item C:/Tools/houdini-ai/houdini_ai.json "$env:USERPROFILE\Documents\houdini22.0\packages\"
```

Then edit the copied file so that `HOUDINI_AI_ROOT` points to your clone. Use forward slashes:

```json
{
    "env": [
        { "HOUDINI_AI_ROOT": "C:/Tools/houdini-ai" }
    ],
    "hpath": "$HOUDINI_AI_ROOT/houdini"
}
```

The package adds `houdini/` to `HOUDINI_PATH`. When the Houdini UI is ready, `uiready.py` starts the
bridge. The bridge writes a session file to `%LOCALAPPDATA%\HoudiniAI\sessions\`, and the MCP server
uses that file to find the session.

If you already have a `uiready.py` somewhere on your `HOUDINI_PATH`, only one of the two files runs. In
that case, add these two lines to your own `uiready.py`:

```python
import houdini_ai_bridge
houdini_ai_bridge.start()
```

### 3. Register the MCP server

For Claude Code:

```powershell
claude mcp add houdini-ai --scope user -- python C:/Tools/houdini-ai/mcp_server.py
```

For any other MCP client, add a stdio server with the command
`python C:/Tools/houdini-ai/mcp_server.py`. If `python` is not on `PATH`, use the full path to
`python.exe`.

### 4. Check that it works

1. Start Houdini 22 and wait until the UI has loaded.
2. Start your MCP client and ask: *"List my Houdini sessions."* The agent calls `houdini_sessions` and
   should return your Houdini's pid, version and current scene.
3. Ask for something small, for example *"Make a torus with a mountain deformer and show me the
   viewport."*

If no session is listed, check the Houdini console for an error from `houdini_ai_bridge`. Also check
that `%LOCALAPPDATA%\HoudiniAI\sessions\` contains a file for your Houdini process.

### Optional setup

- **HDK guide in the docs.** `houdini_docs` already searches the installed help and the HDK samples. To
  add the narrative HDK guide from sidefx.com as well, run `python knowledge/fetch_hdk.py` once.
- **Houdini install location.** The server reads `$HFS` from the open session and caches it. To set it
  yourself, set `HOUDINI_AI_HFS` to your Houdini install folder.
- **Automatic self-improvement.** When a session with 5 or more tool calls ends, the server starts
  `improve.py` in the background. `improve.py` calls `claude -p` and can commit changes to `harness/`.
  To turn this off, set `HOUDINI_AI_AUTO_IMPROVE=0` in the MCP server's environment.
- **Rebuilding the knowledge tree.** This is only needed for another Houdini version. With Houdini open,
  run `python knowledge/build_corpus.py`, then `python knowledge/build_tree.py`. This makes many LLM
  calls.

## Repository layout

| Path | Contents |
|---|---|
| `mcp_server.py` | MCP server (stdio, JSON-RPC). Tool definitions and dispatch. |
| `houdini_tools.py` | Helper code that the server sends to the session (inspect, find types, node type). |
| `houdini/python3.13libs/houdini_ai_bridge.py` | Bridge inside Houdini: local socket, token, main-thread execution, dialog guard. |
| `houdini_ai.json` | Houdini package file. |
| `harness/` | Agent instructions, skills, error hints and the lesson library. See `harness/README.md`. |
| `knowledge/` | Documentation corpus builder, HDK guide fetcher and the prebuilt summary tree. |
| `native/` | CMake template for HDK plugins built by `houdini_build_plugin`. |
| `improve.py`, `llm.py` | Self-improvement step and headless `claude -p` calls. |
| `research/` | Design research: other Houdini AI projects, official SideFX control mechanisms, Windows isolation. |

Trajectories of your sessions go to `logs/`, which git ignores. They contain the code that ran in your
scenes, so they stay on your machine.
