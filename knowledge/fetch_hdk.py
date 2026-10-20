"""Fetch the HDK guide (the narrative "_h_d_k__*" pages of https://www.sidefx.com/docs/hdk/) as text.

Only the guide pages are crawled: starting at index.html, follow links to _h_d_k__*.html pages. The
per-class / per-file reference pages are skipped (generated from $HFS/toolkit/include, which is local
and searchable directly). Output: knowledge/hdk/<page>.txt, read by build_corpus.py.

Usage: python knowledge/fetch_hdk.py
"""

import html
import os
import re
import urllib.request
from html.parser import HTMLParser

BASE = "https://www.sidefx.com/docs/hdk/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hdk")
GUIDE = re.compile(r'href="(_h_d_k__[A-Za-z0-9_]+\.html)')


class Text(HTMLParser):
    """Text of doxygen's <div class="contents">, headings as '== x ==', code kept verbatim."""

    def __init__(self):
        super().__init__()
        self.out, self.depth, self.pre, self.skip = [], 0, 0, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.depth:
            self.depth += tag == "div"
        elif tag == "div" and "contents" in (a.get("class") or "").split():
            self.depth = 1
            return
        if not self.depth:
            return
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("pre",) or (tag == "div" and "fragment" in (a.get("class") or "")):
            self.pre += 1
            self.out.append("\n```\n")
        elif re.fullmatch(r"h[1-4]", tag):
            self.out.append("\n\n== ")
        elif tag in ("p", "br", "div", "tr", "li", "dt", "dd"):
            self.out.append("\n" + ("- " if tag == "li" else ""))

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
            if self.pre and self.depth:
                pass
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag == "pre" and self.pre:
            self.pre -= 1
            self.out.append("\n```\n")
        elif re.fullmatch(r"h[1-4]", tag):
            self.out.append(" ==\n")

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.out.append(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self):
        t = "".join(self.out)
        t = re.sub(r"[ \t]+\n", "\n", t)
        return re.sub(r"\n{3,}", "\n\n", t).strip() + "\n"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "houdini-ai docs fetch"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf8", "replace")


def main():
    os.makedirs(OUT, exist_ok=True)
    seen, queue = set(), ["index.html"]
    while queue:
        page = queue.pop(0)
        if page in seen:
            continue
        seen.add(page)
        try:
            src = get(BASE + page)
        except OSError as e:
            print("skip", page, e)
            continue
        queue += [p for p in GUIDE.findall(src) if p not in seen]
        if page == "index.html":
            continue
        title = re.search(r"<title>(.*?)</title>", src, re.S)
        p = Text()
        p.feed(src)
        body = "= %s =\n#source: %s\n\n%s" % (html.unescape(title.group(1)).strip() if title else page, BASE + page, p.text())
        with open(os.path.join(OUT, page[:-5] + ".txt"), "w", encoding="utf8") as fp:
            fp.write(body)
    print("guide pages:", len(seen) - 1)


if __name__ == "__main__":
    main()
