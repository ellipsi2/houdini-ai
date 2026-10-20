"""Build knowledge/corpus/leaves.jsonl: every Houdini doc page, split into leaves.

Sources (nothing guessed):
  1. mcp_server.docs(): every .txt in $HFS/houdini/help/*.zip, loose help txt (third-party
     licenses/ skipped), the HDK guide (knowledge/fetch_hdk.py) and $HFS/toolkit/samples sources
  2. embedded help of every HDA node type installed in the live session that has no page in
     (1) -- third-party and user HDAs                key: hda/<Category>/<type>
A page over LEAF_MAX bytes is split at its section headings into several leaves in a row.

Usage: python knowledge/build_corpus.py   (Houdini must be open for source 3)
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mcp_server  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus")
LEAF_MAX = 12000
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
    docs = mcp_server.docs()  # help zips, loose help txt, HDK guide, HDK samples (see its docstring)
    os.makedirs(OUT, exist_ok=True)
    srcs = list(docs.items())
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
