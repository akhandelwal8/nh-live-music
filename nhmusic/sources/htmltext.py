"""Turn a web page into compact readable text, keeping link targets."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "select"}
BLOCK = {"p", "div", "li", "tr", "td", "th", "br", "section", "article", "header", "footer",
         "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "time", "ul", "ol", "table", "main", "aside"}


class _Text(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.parts = []
        self.skip = 0
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
            return
        if tag in BLOCK:
            self.parts.append("\n")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            ok = href and not href.startswith(("#", "mailto:", "tel:", "javascript:"))
            self.links.append(urljoin(self.base, href) if ok else None)
        if tag == "img" and not self.skip:
            alt = dict(attrs).get("alt")
            if alt:
                self.parts.append(f" {alt} ")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")
        elif tag == "img":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag == "a" and self.links:
            href = self.links.pop()
            if href and not self.skip:
                self.parts.append(f" <{href}> ")
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def page_text(html: str, base_url: str, limit: int | None = None) -> str:
    p = _Text(base_url)
    p.feed(html)
    p.close()
    lines, prev = [], None
    for line in "".join(p.parts).split("\n"):
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if line and line != prev:
            lines.append(line)
        prev = line or prev
    text = "\n".join(lines)
    return text[:limit] if limit else text
