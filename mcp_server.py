"""houdini-ai MCP server (stdio, stdlib only).

Talks to the bridge (houdini/python3.13libs/houdini_ai_bridge.py) that runs inside
each open Houdini GUI session. Sessions advertise themselves in SESSION_DIR.
"""

import ast
import base64
import glob
import json
import os
import socket
import sys
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "HoudiniAI")
SESSION_DIR = os.path.join(STATE_DIR, "sessions")
HFS_CACHE = os.path.join(STATE_DIR, "hfs.txt")
CAPTURE_DIR = os.path.join(tempfile.gettempdir(), "houdini_ai_captures")

HARNESS = os.path.join(HERE, "harness")
KNOWLEDGE = os.path.join(HERE, "knowledge")
LOG_DIR = os.path.join(HERE, "logs")
RUN_ID = time.strftime("%Y%m%d-%H%M%S") + "-%d" % os.getpid()
CLIP = 30_000  # tool output kept in the trajectory log: its start and end, 30,000 chars in all
_seq = 0


def skills():
    out = {}
    for path in sorted(glob.glob(os.path.join(HARNESS, "skills", "*.md"))):
        with open(path, encoding="utf8") as fp:
            body = fp.read()
        m = re.match(r"---\s*\n(.*?)\n---\s*\n", body, re.S)
        meta = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M)) if m else {}
        out[meta.get("name", os.path.basename(path)[:-3])] = (meta.get("trigger", ""), body)
    return out


def instructions():
    with open(os.path.join(HARNESS, "instructions.md"), encoding="utf8") as fp:
        out = fp.read().rstrip() + "\n"
    sk = skills()
    if sk:
        out += "\nSkills (load with houdini_skill when the trigger matches):\n" + "".join(
            "- %s: %s\n" % (n, t) for n, (t, _) in sk.items())
    return out

TOOLS = [
    {
        "name": "houdini_sessions",
        "description": "List open Houdini GUI sessions that have the houdini-ai bridge (pid, version, current hip).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "houdini_exec",
        "description": (
            "Run Python inside the user's open Houdini GUI session, on Houdini's main thread. Full `hou` "
            "access (hou.ui, panes, viewers, nodes, PDG, renders, hscript via hou.hscript). Namespace persists "
            "between calls. Value of a trailing expression is returned. Modal dialogs, MPlay flipbooks and "
            "save prompts are blocked; windows never get activated. Long-running code freezes the user's "
            "Houdini UI until it finishes, so keep steps short."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "pid": {"type": "integer", "description": "Session pid; optional when only one session is open."},
                "timeout": {"type": "number", "default": 600},
            },
            "required": ["code"],
        },
    },
    {
        "name": "houdini_capture",
        "description": (
            "Return a PNG of the session: 'viewport' (Scene Viewer flipbook of the current frame, written "
            "to disk), 'network' (network editor pane), or 'window' (whole Houdini main window)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "enum": ["viewport", "network", "window"], "default": "viewport"},
                "pid": {"type": "integer"},
            },
        },
    },
    {
        "name": "houdini_find_types",
        "description": (
            "Search node types installed in the live session (built-in, SideFX Labs, user HDAs) by name or "
            "description words. Returns Category/name \"Label\" and HDA source. Hidden/deprecated excluded by default."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "category": {"type": "string", "description": "Sop, Object, Lop, Dop, Vop, Cop, Top, Driver, Chop, ..."},
                "include_hidden": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 40},
                "pid": {"type": "integer"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "houdini_node_type",
        "description": (
            "Exact definition of a node type from the live session: inputs/outputs, source, docs page, and every "
            "parm as name (label) type[components] default range menu{token=label} conditions, grouped by folder."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "description": "e.g. 'sop/attribwrangle' or 'scatter::2.0' with category"},
                "category": {"type": "string"},
                "filter": {"type": "string", "description": "Only parms whose line contains this text."},
                "max_parms": {"type": "integer", "default": 400},
                "pid": {"type": "integer"},
            },
            "required": ["type"],
        },
    },
    {
        "name": "houdini_inspect",
        "description": (
            "State of a node after cooking: errors, warnings, flags, connections, non-default parms (with "
            "expressions), children; SOP/OBJ geometry counts, bbox, prim types, attributes, groups; LOP stage prims."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "cook": {"type": "boolean", "default": True},
                "pid": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "houdini_docs",
        "description": (
            "Offline Houdini 22.0 help (nodes, HOM, VEX, hscript, expressions, Solaris, PDG, ...). Pass `query` "
            "to search (returns page keys) or `page` to read one, e.g. nodes/sop/scatter, hom/hou/Geometry, "
            "vex/functions/pcopen, commands/opadd. For a node type use the exact page houdini_node_type prints "
            "(nodes/sop/scatter::2.0, trailing :: = unversioned) so the docs match that version."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "page": {"type": "string"},
                "offset": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "houdini_knowledge",
        "description": (
            "Map of the WHOLE Houdini 22.0 documentation (every help page, read and summarized into a "
            "binary tree of one-line summaries, OptMem style). No args: the view, ~96 KB of lines "
            "'id+n|[first page .. last page] summary' covering everything. zoom: id and n of a line opens it "
            "into the two lines it was made from (depth up to 4 opens more levels at once); n=1 returns that "
            "page (section) text whole. Zoom until you have the fact whole before acting."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "n": {"type": "integer", "description": "power of 2; id is a multiple of n"},
                "depth": {"type": "integer", "default": 1},
            },
        },
    },
    {
        "name": "houdini_probe",
        "description": (
            "Try something and undo it: runs `code` as one undo step, then `evidence` (a Python expression "
            "or code whose trailing expression is returned; houdini_tools helpers such as _hai_inspect(path) "
            "are available), then undoes the step so the scene is back as it was. Use it to compare "
            "candidate approaches (skill probe-compare). Files written to disk are not undone."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "evidence": {"type": "string"},
                "pid": {"type": "integer"},
                "timeout": {"type": "number", "default": 600},
            },
            "required": ["code", "evidence"],
        },
    },
    {
        "name": "houdini_skill",
        "description": "Load a harness skill (a workflow) by name; names and triggers are listed in the server instructions.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "houdini_lessons",
        "description": (
            "Lessons earlier tasks proved (cue, lesson, evidence, confidence), most relevant first. Call at the "
            "start of every task with the user's request as `query`."
        ),
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "houdini_record_lesson",
        "description": (
            "Save one lesson this task proved, so houdini_lessons returns it in later tasks. Record it as soon as "
            "the evidence is in hand, one call per lesson. Too generic never helps ('be careful with parms'); too "
            "specific never fires again ('the box was 2 units')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "cue": {"type": "string", "description": "The shape of situation the lesson applies to."},
                "lesson": {"type": "string", "description": "What to do, stated so it can be applied and checked."},
                "evidence": {"type": "string", "description": "What you observed that proves it: the error text, the check that passed."},
                "confidence": {"type": "string", "description": "e.g. high (reproduced), medium (seen once), low (inferred)."},
            },
            "required": ["cue", "lesson", "evidence", "confidence"],
        },
    },
    {
        "name": "houdini_build_plugin",
        "description": (
            "Compile a native HDK C++ plugin (custom SOP/DOP/LOP/VOP/ROP/HOM extension...) with the MSVC toolset "
            "Houdini's hcustom selects (ABI-compatible) via the official toolkit CMake. `project` is a folder name "
            "under native/ (sources *.C/*.cpp/*.h; a CMakeLists from native/CMakeLists.template.txt is added if "
            "missing; DLL installed to the houdini_ai package dso folder) or an absolute path to an existing CMake "
            "project. Houdini loads DSOs at startup; a running session can load a new one with "
            "hou.<context>NodeTypeCategory().loadDSO(path). A DLL a running Houdini has loaded is locked and "
            "cannot be replaced: rebuild under a new project and operator name, or after a restart. For code that "
            "changes often, prototype with inlinecpp (skill native-node)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "config": {"type": "string", "enum": ["Release", "RelWithDebInfo", "Debug"], "default": "Release"},
                "clean": {"type": "boolean", "default": False},
            },
            "required": ["project"],
        },
    },
    {
        "name": "houdini_image",
        "description": "Return an image file from disk (e.g. a render Houdini wrote) so it can be viewed.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
]

CAPTURE_CODE = r'''
import hou, os
_path = %(path)r
_target = %(target)r
if _target == "viewport":
    _sv = hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)
    if _sv is None:
        raise RuntimeError("no Scene Viewer pane open")
    _fs = _sv.flipbookSettings().stash()
    _fs.outputToMPlay(False)
    _f = hou.frame()
    _fs.frameRange((_f, _f))
    _fs.output(_path)
    _sv.flipbook(_sv.curViewport(), _fs)
else:
    if _target == "network":
        _pane = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
        if _pane is None:
            raise RuntimeError("no Network Editor pane open")
        _r = _pane.qtScreenGeometry()
        _win = hou.qt.mainWindow()
        _tl = _win.mapFromGlobal(_r.topLeft())
        from PySide6 import QtCore
        _img = _win.grab(QtCore.QRect(_tl, _r.size()))
    else:
        _img = hou.qt.mainWindow().grab()
    if not _img.save(_path, "PNG"):
        raise RuntimeError("QPixmap.save failed")
os.path.getsize(_path)
'''


def sessions():
    out = []
    for path in glob.glob(os.path.join(SESSION_DIR, "*.json")):
        try:
            with open(path) as fp:
                info = json.load(fp)
            socket.create_connection(("127.0.0.1", info["port"]), timeout=2).close()
        except (OSError, ValueError, KeyError):
            try:
                os.remove(path)  # stale: Houdini exited without cleanup
            except OSError:
                pass
            continue
        out.append(info)
    return out


def pick(pid):
    live = sessions()
    if pid is not None:
        live = [s for s in live if s["pid"] == pid]
    if not live:
        raise RuntimeError(
            "No Houdini session with the houdini-ai bridge is open%s. Start Houdini normally "
            "(the houdini_ai package starts the bridge when the UI is ready)." % ("" if pid is None else " with pid %d" % pid))
    if len(live) > 1:
        raise RuntimeError("Several sessions open, pass pid: %s" % [s["pid"] for s in live])
    return live[0]


def call(code, pid=None, timeout=600, evidence=None):
    s = pick(pid)
    req = {"token": s["token"], "code": code}
    if evidence is not None:
        req["evidence"] = evidence
    with socket.create_connection(("127.0.0.1", s["port"]), timeout=timeout) as conn, conn.makefile("rwb") as f:
        f.write((json.dumps(req) + "\n").encode())
        f.flush()
        line = f.readline()
    if not line:
        raise RuntimeError("bridge closed the connection")
    return json.loads(line)


def text(s, error=False):
    return {"content": [{"type": "text", "text": s}], "isError": error}


def image(path):
    ext = os.path.splitext(path)[1].lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
            ".webp": "image/webp"}.get(ext)
    if mime is None:
        return text("unsupported image type %r; write PNG/JPEG from Houdini" % ext, True)
    with open(path, "rb") as fp:
        data = base64.b64encode(fp.read()).decode()
    return {"content": [{"type": "image", "data": data, "mimeType": mime}, {"type": "text", "text": path}]}


def tools_call(expr, pid, timeout=300):
    with open(os.path.join(HERE, "houdini_tools.py"), encoding="utf8") as fp:
        src = fp.read()
    r = call(src + "\n" + expr, pid, timeout)
    if not r.get("ok"):
        return text(r.get("error", json.dumps(r)).strip().splitlines()[-1], True)
    return text(ast.literal_eval(r["result"]))  # repr of a str produced by houdini_tools


def find_hfs():
    hfs = os.environ.get("HOUDINI_AI_HFS")
    if not hfs:
        try:
            hfs = ast.literal_eval(call('hou.text.expandString("$HFS")', None, 10)["result"])
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(HFS_CACHE, "w") as fp:
                fp.write(hfs)
        except (RuntimeError, OSError, KeyError):
            if os.path.exists(HFS_CACHE):
                with open(HFS_CACHE) as fp:
                    hfs = fp.read().strip()
    if not hfs or not os.path.isdir(os.path.join(hfs, "houdini", "help")):
        raise RuntimeError("Houdini install not found: open Houdini once or set HOUDINI_AI_HFS")
    return hfs


_docs = {}


SAMPLE_EXT = (".C", ".cpp", ".h", ".py", ".vfl", ".txt", ".TXT", ".json", ".ui", ".sh")


def docs():
    """Every documentation page, in a fixed order:
      <zip>/<path>        .txt in $HFS/houdini/help/*.zip
      <dir>/<path>        loose $HFS/houdini/help/<dir>/**.txt (third-party licenses/ skipped)
      hdk/<page>          HDK guide pages fetched by knowledge/fetch_hdk.py
      hdk_samples/<path>  official HDK sample sources in $HFS/toolkit/samples (key keeps the extension)"""
    if not _docs:
        hfs = find_hfs()
        help_dir = os.path.join(hfs, "houdini", "help")
        for z in sorted(glob.glob(os.path.join(help_dir, "*.zip"))):
            book = os.path.splitext(os.path.basename(z))[0]
            with zipfile.ZipFile(z) as zf:
                for n in sorted(zf.namelist()):
                    if n.endswith(".txt"):
                        _docs["%s/%s" % (book, n[:-4])] = zf.read(n).decode("utf8", "replace")
        loose = sorted(glob.glob(os.path.join(help_dir, "*", "**", "*.txt"), recursive=True))
        hdk = sorted(glob.glob(os.path.join(KNOWLEDGE, "hdk", "*.txt")))
        samples = sorted(p for p in glob.glob(os.path.join(hfs, "toolkit", "samples", "**", "*"), recursive=True)
                         if p.endswith(SAMPLE_EXT) or os.path.basename(p) == "CMakeLists.txt")
        for paths, root, prefix, strip in ((loose, help_dir, "", True), (hdk, os.path.join(KNOWLEDGE, "hdk"), "hdk/", True),
                                           (samples, os.path.join(hfs, "toolkit", "samples"), "hdk_samples/", False)):
            for path in paths:
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                if rel.startswith("licenses/") or not os.path.isfile(path):
                    continue
                with open(path, encoding="utf8", errors="replace") as fp:
                    _docs[prefix + (rel[:-4] if strip else rel)] = fp.read()
    return _docs


def doc_title(t):
    m = re.match(r"\s*=\s*(.+?)\s*=", t)
    s = re.search(r'"""(.+?)"""', t, re.S)
    return (m.group(1) if m else "?"), (" ".join(s.group(1).split())[:160] if s else "")


def versioned_page(d, key):
    """Node type name -> help page. 'nodes/sop/scatter::2.0' picks the page whose '#version:' matches
    (help keeps the newest version at <name>.txt with #version, older ones at <name>-*.txt); a trailing
    '::' means unversioned. Namespaces map to '--' (kinefx::adapttoterrain -> kinefx--adapttoterrain)."""
    folder, _, name = key.rpartition("/")
    parts = name.split("::")
    version = parts.pop() if len(parts) > 1 and re.fullmatch(r"[\d.]*", parts[-1]) else ""
    base = folder + "/" + "--".join(parts)
    cands = [k for k in d if k == base or k.startswith(base + "-")]
    for k in cands:
        m = re.search(r"^#version:\s*(\S+)", d[k], re.M)
        if (m.group(1) if m else "") == version:
            return k
    return base if base in d else key


def docs_tool(args):
    d = docs()
    page = args.get("page")
    if page:
        key = page.strip("/").removesuffix(".txt")
        if "::" in key:
            key = versioned_page(d, key)
        if key not in d:
            close = [k for k in d if k.endswith("/" + key.rsplit("/", 1)[-1])][:20]
            return text("no page %r. Similar: %s" % (key, close), True)
        body, off = d[key], args.get("offset", 0)
        chunk = body[off:off + 40000]
        more = "\n\n[... %d more chars: offset=%d]" % (len(body) - off - 40000, off + 40000) if len(body) > off + 40000 else ""
        return text(chunk + more)
    words = (args.get("query") or "").lower().split()
    if not words:
        return text("pass query or page", True)
    hits = []
    for key, body in d.items():
        low = body.lower()
        if not all(w in low or w in key.lower() for w in words):
            continue
        title = doc_title(body)[0].lower()
        score = sum(100 * (w in title) + 50 * (w in key.lower()) + min(low.count(w), 30) for w in words)
        hits.append((-score, key))
    hits.sort()
    lim = args.get("limit", 20)
    lines = ["%s — %s — %s" % ((k,) + doc_title(d[k])) for _, k in hits[:lim]]
    return text("\n".join(lines) + ("\n... %d more" % (len(hits) - lim) if len(hits) > lim else "") or "no match")


_tree = {}


def tree():
    """Load the OptMem docs tree built by knowledge/build_tree.py."""
    if not _tree:
        view_path = os.path.join(KNOWLEDGE, "tree", "view.json")
        if not os.path.exists(view_path):
            raise RuntimeError("docs tree not built yet: run knowledge/build_corpus.py then knowledge/build_tree.py")
        with open(view_path, encoding="utf8") as fp:
            v = json.load(fp)
        nodes = {}
        with open(os.path.join(KNOWLEDGE, "tree", "nodes.jsonl"), encoding="utf8") as fp:
            for line in fp:
                r = json.loads(line)
                nodes[(r["l"], r["i"])] = r["text"]
        with open(os.path.join(KNOWLEDGE, "corpus", "leaves.jsonl"), encoding="utf8") as fp:
            leaves = [json.loads(line) for line in fp]
        _tree.update(counts=v["counts"], view=[tuple(x) for x in v["view"]], nodes=nodes, leaves=leaves)
    return _tree


def tree_line(l, i):
    t = tree()
    a, b = i << l, min(len(t["leaves"]), (i + 1) << l) - 1
    k0, k1 = t["leaves"][a]["key"], t["leaves"][b]["key"]
    span = k0 if k0 == k1 else "%s .. %s" % (k0, k1)
    return "%d+%d|[%s] %s" % (a, 1 << l, span, " ".join(t["nodes"][(l, i)].split()))


def knowledge_tool(args):
    t = tree()
    if args.get("id") is None:
        return text("<docs>\n%s\n</docs>" % "\n".join(tree_line(l, i) for l, i in t["view"]))
    ident, n = int(args["id"]), int(args.get("n", 1))
    l = n.bit_length() - 1
    if n < 1 or n != 1 << l or ident % n or l >= len(t["counts"]) or ident // n >= t["counts"][l]:
        return text("bad zoom(%d, %d): n must be a power of 2 and id a multiple of n inside the tree" % (ident, n), True)
    if n == 1:
        lf = t["leaves"][ident]
        return text("page %s (part %d of %d)\n\n%s" % (lf["key"], lf["part"], lf["parts"], lf["text"]))
    level = [(l, ident // n)]
    for _ in range(max(1, min(4, int(args.get("depth", 1))))):
        nxt = []
        for ll, ii in level:
            if ll == 0:
                nxt.append((ll, ii))
                continue
            nxt += [(ll - 1, 2 * ii)] + ([(ll - 1, 2 * ii + 1)] if 2 * ii + 1 < t["counts"][ll - 1] else [])
        level = nxt
    return text("\n".join(tree_line(ll, ii) for ll, ii in level))


LESSON_FIELDS = ("cue", "lesson", "evidence", "confidence")


def lesson_rows():
    path = os.path.join(HARNESS, "library", "experience.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf8") as fp:
        return [json.loads(line) for line in fp if line.strip()]


def record_lesson_tool(args):
    row = {k: " ".join(str(args.get(k, "")).split()) for k in LESSON_FIELDS}
    missing = [k for k in LESSON_FIELDS if not row[k]]
    if missing:
        return text("not saved, empty: %s" % ", ".join(missing), True)
    if any(r.get("cue") == row["cue"] and r.get("lesson") == row["lesson"] for r in lesson_rows()):
        return text("already recorded")
    row.update(date=time.strftime("%Y-%m-%d"), run=RUN_ID)
    os.makedirs(os.path.join(HARNESS, "library"), exist_ok=True)
    with open(os.path.join(HARNESS, "library", "experience.jsonl"), "a", encoding="utf8") as fp:
        fp.write(json.dumps(row, ensure_ascii=False) + "\n")
    return text("saved lesson %d" % len(lesson_rows()))


def lessons_tool(args):
    rows = lesson_rows()
    if not rows:
        return text("no lessons recorded yet")
    words = set(re.findall(r"\w+", args.get("query", "").lower()))
    scored = sorted(rows, key=lambda r: -len(words & set(re.findall(r"\w+", (r.get("cue", "") + " " + r.get("lesson", "")).lower()))))
    return text("\n\n".join("cue: %(cue)s\nlesson: %(lesson)s\nevidence: %(evidence)s\nconfidence: %(confidence)s" % {
        k: r.get(k, "") for k in LESSON_FIELDS} for r in scored[:12]))


def hints_for(result_text):
    path = os.path.join(HARNESS, "hints.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf8") as fp:
        for line in fp:
            try:
                h = json.loads(line)
                if re.search(h["pattern"], result_text):
                    out.append(h["hint"])
            except (ValueError, KeyError, re.error):
                continue
    return out[:3]


def log(tool, args, result):
    global _seq
    _seq += 1
    body = "\n".join(c.get("text", "[%s]" % c.get("type")) for c in result.get("content", []))
    if len(body) > CLIP:
        body = body[:CLIP // 2] + "\n[... %d chars clipped ...]\n" % (len(body) - CLIP) + body[-CLIP // 2:]
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(os.path.join(LOG_DIR, RUN_ID + ".jsonl"), "a", encoding="utf8") as fp:
        fp.write(json.dumps({"run": RUN_ID, "seq": _seq, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool,
                             "args": args, "isError": bool(result.get("isError")), "result": body},
                            ensure_ascii=False) + "\n")
        fp.flush()


def improve_after_exit():
    """Harness² harnessing-level step on this run's trajectory, in a background process."""
    if _seq < 5 or os.environ.get("HOUDINI_AI_AUTO_IMPROVE", "1") == "0":
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    out = open(os.path.join(LOG_DIR, RUN_ID + ".improve.log"), "a", encoding="utf8")
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
    cmd = [sys.executable, os.path.join(HERE, "improve.py"), "--run", RUN_ID]
    try:
        subprocess.Popen(cmd, cwd=HERE, stdout=out, stderr=out, creationflags=flags | 0x01000000)  # BREAKAWAY_FROM_JOB
    except OSError:
        subprocess.Popen(cmd, cwd=HERE, stdout=out, stderr=out, creationflags=flags)


NATIVE = os.path.join(HERE, "native")
DSO_DIR = os.path.join(HERE, "houdini", "dso")
NO_WINDOW = 0x08000000


def msvc_dir(hfs):
    """The MSVC toolset hcustom picks for this Houdini build (its compiler range is ABI-compatible)."""
    p = subprocess.run([os.path.join(hfs, "bin", "hcustom.exe"), "--output_msvcdir"], capture_output=True,
                       text=True, creationflags=NO_WINDOW)
    m = re.search(r"MSVCDir\s*=\s*(.+)", p.stdout)
    if not m:
        raise RuntimeError("hcustom --output_msvcdir gave no MSVCDir: %s %s" % (p.stdout, p.stderr))
    return m.group(1).strip()


def build_plugin(args):
    hfs = find_hfs()
    proj = args["project"]
    src = proj if os.path.isabs(proj) else os.path.join(NATIVE, proj)
    if not os.path.isdir(src):
        return text("no project folder %s" % src, True)
    if not os.path.exists(os.path.join(src, "CMakeLists.txt")):
        shutil.copy(os.path.join(NATIVE, "CMakeLists.template.txt"), os.path.join(src, "CMakeLists.txt"))
    msvc = msvc_dir(hfs)  # .../Microsoft Visual Studio/<ver>/<edition>/VC/Tools/MSVC/<toolset>
    vs_root = os.path.normpath(os.path.join(msvc, "..", "..", "..", ".."))
    cmake = os.path.join(vs_root, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "CMake", "bin", "cmake.exe")
    gen = {"2022": "Visual Studio 17 2022", "18": "Visual Studio 18 2026"}.get(os.path.basename(os.path.dirname(vs_root)))
    if not os.path.exists(cmake) or gen is None:
        return text("CMake / generator not found for MSVC at %s" % msvc, True)
    build = os.path.join(src, "build")
    if args.get("clean"):
        shutil.rmtree(build, ignore_errors=True)
    os.makedirs(DSO_DIR, exist_ok=True)
    env = dict(os.environ, HFS=hfs)
    cfg = args.get("config", "Release")
    # The VS instance that owns hcustom's MSVCDir builds with its default toolset, i.e. that MSVCDir.
    steps = [[cmake, "-S", src, "-B", build, "-G", gen, "-A", "x64", "-DHAI_DSO_DIR=" + DSO_DIR.replace("\\", "/")],
             [cmake, "--build", build, "--config", cfg, "--", "/nologo", "/v:minimal", "/nodeReuse:false"]]
    log_lines = []
    for cmd in steps:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8", errors="replace", env=env,
                           creationflags=NO_WINDOW, timeout=1800)
        out = p.stdout + p.stderr
        log_lines += [l for l in out.splitlines() if re.search(r"error|warning C|-> |CMake Error|LNK", l)]
        if p.returncode:
            msg = "\n".join(log_lines[-80:]) or out[-6000:]
            if "LNK1104" in out or "LNK1168" in out:
                msg += ("\n\nThe DLL is locked, most likely loaded by a running Houdini. Rebuild after the user "
                        "restarts Houdini, or build under a new project name.")
            return text("build failed (%s):\n%s" % (os.path.basename(cmd[1]) if cmd[1] != "--build" else "build", msg), True)
    built = [l.split("-> ", 1)[1].strip() for l in log_lines if "-> " in l]
    return text("built: %s\nwarnings/errors:\n%s\n\nLoad it: hou.<context>NodeTypeCategory().loadDSO(path) in the running "
                "session (first load of this DLL only), or after the user restarts Houdini. Verify with "
                "hou.hscript('dsoinfo') and houdini_find_types." % (
                    built, "\n".join(l for l in log_lines if "-> " not in l)[-4000:] or "-"))


def run_tool(name, args):
    if name == "houdini_build_plugin":
        return build_plugin(args)
    if name == "houdini_knowledge":
        return knowledge_tool(args)
    if name == "houdini_probe":
        with open(os.path.join(HERE, "houdini_tools.py"), encoding="utf8") as fp:
            src = fp.read()
        r = call(args["code"], args.get("pid"), args.get("timeout", 600), evidence=src + "\n" + args["evidence"])
        return text(json.dumps(r, indent=1, ensure_ascii=False),
                    not r.get("ok") or not r.get("reverted") or "evidence_error" in r)
    if name == "houdini_skill":
        sk = skills()
        if args["name"] not in sk:
            return text("no skill %r; skills: %s" % (args["name"], sorted(sk)), True)
        return text(sk[args["name"]][1])
    if name == "houdini_lessons":
        return lessons_tool(args)
    if name == "houdini_record_lesson":
        return record_lesson_tool(args)
    if name == "houdini_find_types":
        return tools_call("_hai_find_types(%r, %r, %r, %r)" % (
            args["query"], args.get("category"), args.get("limit", 40), args.get("include_hidden", False)), args.get("pid"))
    if name == "houdini_node_type":
        return tools_call("_hai_node_type(%r, %r, %r, %r)" % (
            args["type"], args.get("category"), args.get("filter"), args.get("max_parms", 400)), args.get("pid"))
    if name == "houdini_inspect":
        return tools_call("_hai_inspect(%r, %r)" % (args["path"], args.get("cook", True)), args.get("pid"), 600)
    if name == "houdini_docs":
        return docs_tool(args)
    if name == "houdini_sessions":
        live = sessions()
        for s in live:
            s.pop("token", None)
            try:
                s["hip"] = call("hou.hipFile.path()", s["pid"], 10).get("result")
            except OSError as e:
                s["hip"] = "unreachable: %s" % e
        return text(json.dumps(live, indent=1))
    if name == "houdini_exec":
        r = call(args["code"], args.get("pid"), args.get("timeout", 600))
        return text(json.dumps(r, indent=1, ensure_ascii=False), not r.get("ok"))
    if name == "houdini_capture":
        os.makedirs(CAPTURE_DIR, exist_ok=True)
        target = args.get("target", "viewport")
        path = os.path.join(CAPTURE_DIR, "%s_%d.png" % (target, os.getpid())).replace("\\", "/")
        if os.path.exists(path):
            os.remove(path)
        r = call(CAPTURE_CODE % {"path": path, "target": target}, args.get("pid"), 120)
        if not r.get("ok") or not os.path.exists(path):
            return text(json.dumps(r, indent=1, ensure_ascii=False), True)
        return image(path)
    if name == "houdini_image":
        return image(args["path"])
    return text("unknown tool %s" % name, True)


def handle(msg):
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "houdini-ai", "version": "0.3.0"},
                "instructions": instructions()}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name, args = params["name"], params.get("arguments") or {}
        try:
            result = run_tool(name, args)
        except Exception as e:
            result = text("%s: %s" % (type(e).__name__, e), True)
        if name in ("houdini_exec", "houdini_probe", "houdini_inspect", "houdini_node_type", "houdini_capture"):
            body = "\n".join(c.get("text", "") for c in result["content"])
            hints = hints_for(body)
            if hints:
                result["content"].append({"type": "text", "text": "\n".join("HINT (harness): " + h for h in hints)})
        try:
            log(name, args, result)
        except OSError:
            pass  # logging must never break a tool call
        return result
    if method == "ping":
        return {}
    raise LookupError(method)


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        if "id" not in msg:
            continue  # notification
        try:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": handle(msg)}
        except LookupError as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "method not found: %s" % e}}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()
    improve_after_exit()


if __name__ == "__main__":
    main()
