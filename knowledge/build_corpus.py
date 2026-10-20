"""Build knowledge/corpus/leaves.jsonl: every Houdini doc page, split into leaves.

Sources (all from the installed Houdini, nothing guessed):
  1. every .txt in $HFS/houdini/help/*.zip            key: <zip>/<path>
  2. every loose .txt under $HFS/houdini/help/<dir>/  key: <dir>/<path>   (licenses/ skipped:
     third-party legal texts, not Houdini documentation)
  3. embedded help of every HDA node type installed in the live session that has no page in
     (1) -- third-party and user HDAs                key: hda/<Category>/<type>
A page over LEAF_MAX bytes is split at its section headings into several leaves in a row.

Usage: python knowledge/build_corpus.py   (Houdini must be open for source 3)
"""

import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mcp_server  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus")
LEAF_MAX = 12000
SKIP_DIRS = {"licenses"}
DOC_DIR = {"Object": "obj", "Driver": "out", "Cop2": "cop2", "CopNet": "copnet", "Manager": "mgr",
           "Director": "dir", "Vop": "vop", "VopNet": "vex"}  # same as houdini_tools._HAI_DOC_DIR

HDA_CODE = r'''
import hou
_rows = []
for _cn, _cat in hou.nodeTypeCategories().items():
    for _n, _t in _cat.nodeTypes().items():
        _d = _t.definition()
        if _d is None:
            continue
        try:
            _h = _t.embeddedHelp()
        except Exception:
            _h = ""
        if _h and _h.strip():
            _rows.append((_cn, _n, _d.libraryFilePath(), _t.description(), _h))
_rows
'''


def pages(hfs):
    help_dir = os.path.join(hfs, "houdini", "help")
    for z in sorted(f for f in os.listdir(help_dir) if f.endswith(".zip")):
        with zipfile.ZipFile(os.path.join(help_dir, z)) as zf:
            for n in sorted(zf.namelist()):
                if n.endswith(".txt"):
                    yield "%s/%s" % (z[:-4], n[:-4]), zf.read(n).decode("utf8", "replace")
    for d in sorted(os.listdir(help_dir)):
        full = os.path.join(help_dir, d)
        if d in SKIP_DIRS or not os.path.isdir(full):
            continue
        for root, _, files in os.walk(full):
            for f in sorted(files):
                if f.endswith(".txt"):
                    p = os.path.join(root, f)
                    rel = os.path.relpath(p, help_dir).replace(os.sep, "/")[:-4]
                    with open(p, encoding="utf8", errors="replace") as fp:
                        yield rel, fp.read()


def hda_pages(docs):
    try:
        r = mcp_server.call(HDA_CODE, None, 600)
    except RuntimeError as e:
        print("no live session, HDA embedded help skipped:", e)
        return
    if not r.get("ok"):
        raise RuntimeError(r.get("error"))
    import ast
    for cat, name, lib, desc, text in ast.literal_eval(r["result"]):
        folder = DOC_DIR.get(cat, cat.lower())
        parts = name.split("::")
        if len(parts) == 1 or not re.fullmatch(r"[\d.]+", parts[-1]):
            parts.append("")
        page = mcp_server.versioned_page(docs, "nodes/%s/%s" % (folder, "::".join(parts)))
        if page in docs:
            continue  # documented in the help zips already
        yield "hda/%s/%s" % (cat, name), "= %s =\n#hda: %s\n#library: %s\n\n%s" % (desc, name, lib, text)


def split(text):
    if len(text.encode()) <= LEAF_MAX:
        return [text]
    blocks = re.split(r"(?m)^(?===?\s|@\w)", text)  # section headings: "== x ==", "@parameters"
    out, cur = [], ""
    for b in blocks:
        while len(b.encode()) > LEAF_MAX:  # a single huge section: cut at paragraph boundaries
            cut = b.rfind("\n\n", 0, LEAF_MAX)
            cut = cut if cut > 0 else LEAF_MAX
            if cur:
                out.append(cur)
                cur = ""
            out.append(b[:cut])
            b = b[cut:]
        if cur and len((cur + b).encode()) > LEAF_MAX:
            out.append(cur)
            cur = ""
        cur += b
    if cur:
        out.append(cur)
    return out


def main():
    hfs = mcp_server.find_hfs()
    docs = mcp_server.docs()
    os.makedirs(OUT, exist_ok=True)
    srcs = list(pages(hfs))
    srcs += list(hda_pages(docs))
    i = 0
    with open(os.path.join(OUT, "leaves.jsonl"), "w", encoding="utf8") as fp:
        for key, text in srcs:
            if not text.strip():
                continue  # empty example input files
            chunks = split(text)
            for k, chunk in enumerate(chunks):
                fp.write(json.dumps({"i": i, "key": key, "part": k + 1, "parts": len(chunks), "text": chunk},
                                    ensure_ascii=False) + "\n")
                i += 1
    print("pages", len(srcs), "leaves", i, "hda pages", sum(1 for k, _ in srcs if k.startswith("hda/")))


if __name__ == "__main__":
    main()
