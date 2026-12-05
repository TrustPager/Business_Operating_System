"""Turn a TrustPager help center article into one plain Markdown file.

Shared by two programs, so a file looks the same however it reached the computer:
- tools/update-docs.py in this kit, which keeps the help articles on the person's computer current
  straight from the public help feed;
- the pack builder TrustPager runs (kit_packs.py), which makes the help-center.zip a first install
  starts from.

Standard library only. Nothing here reads or writes files or the network.
"""

from __future__ import annotations

import html.parser
import re

HELP_SITE = "https://www.trustpager.com/help-center"
# An article's slug becomes its file name, so only this shape is ever accepted.
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,150}")
# Names Windows will not use for a file, whatever the extension.
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def usable_slug(slug: object) -> bool:
    """True when a slug can safely become a file name on every system."""
    return isinstance(slug, str) and bool(SLUG_RE.fullmatch(slug)) and slug not in _RESERVED


BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "pre", "blockquote", "table", "tr", "div",
          "section", "figure", "figcaption", "details", "summary"}


class ToMarkdown(html.parser.HTMLParser):
    """Article HTML to plain Markdown. Covers the tags the help center editor writes; anything else
    keeps its text and loses its tag."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.lists: list[list] = []     # [kind, counter]
        self.href: list[str | None] = []
        self.pre = 0
        self.skip = 0
        self.cells: list[str] | None = None
        self.cell_start = 0
        self.rows = 0
        self.quote = 0

    def emit(self, text: str) -> None:
        self.out.append(text)

    def block(self) -> None:
        joined = "".join(self.out)
        if joined and not joined.endswith("\n\n"):
            self.out.append("\n" if joined.endswith("\n") else "\n\n")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.block()
            # The article title is the file's only level 1 heading.
            self.emit("#" * min(max(int(tag[1]), 2), 6) + " ")
        elif tag in ("p", "div", "section", "figure", "details"):
            if not self.lists and self.cells is None:
                self.block()
        elif tag in ("ul", "ol"):
            if not self.lists:
                self.block()
            self.lists.append([tag, 0])
        elif tag == "li":
            depth = max(len(self.lists) - 1, 0)
            if self.out and not "".join(self.out[-1:]).endswith("\n"):
                self.emit("\n")
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                self.emit("   " * depth + f"{self.lists[-1][1]}. ")
            else:
                self.emit("   " * depth + "- ")
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag == "code" and not self.pre:
            self.emit("`")
        elif tag == "pre":
            self.block()
            self.emit("```\n")
            self.pre += 1
        elif tag == "br":
            self.emit("\n")
        elif tag == "hr":
            self.block()
            self.emit("---\n\n")
        elif tag == "a":
            self.href.append(a.get("href"))
            self.emit("[")
        elif tag == "img":
            src = a.get("src") or ""
            if src and not src.startswith("data:"):
                self.emit(f"![{a.get('alt') or 'image'}]({src})")
        elif tag == "blockquote":
            self.block()
            self.emit("> ")
            self.quote += 1
        elif tag == "table":
            self.block()
            self.rows = 0
        elif tag == "tr":
            self.cells = []
        elif tag in ("td", "th"):
            self.cell_start = len(self.out)
        elif tag in ("iframe", "video"):
            src = a.get("src")
            if src:
                self.block()
                self.emit(f"Video: {src}\n\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(self.skip - 1, 0)
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "figure", "details", "blockquote"):
            if tag == "blockquote":
                self.quote = max(self.quote - 1, 0)
            if not self.lists and self.cells is None:
                self.block()
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            if not self.lists:
                self.block()
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag == "code" and not self.pre:
            self.emit("`")
        elif tag == "pre":
            self.pre = max(self.pre - 1, 0)
            self.emit("\n```\n\n")
        elif tag == "a":
            href = self.href.pop() if self.href else None
            self.emit(f"]({href})" if href else "]")
        elif tag in ("td", "th") and self.cells is not None:
            text = "".join(self.out[self.cell_start:])
            del self.out[self.cell_start:]
            self.cells.append(" ".join(text.split()).replace("|", "\\|"))
        elif tag == "tr" and self.cells is not None:
            self.emit("| " + " | ".join(self.cells) + " |\n")
            if self.rows == 0:
                self.emit("|" + " --- |" * len(self.cells) + "\n")
            self.rows += 1
            self.cells = None
        elif tag == "table":
            self.emit("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.pre:
            self.emit(data)
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip():
            # Keep one space between inline pieces, never at the start of a line.
            if self.out and not self.out[-1].endswith(("\n", " ")):
                self.emit(" ")
            return
        if self.out and self.out[-1].endswith("\n"):
            text = text.lstrip()
        self.emit(text)

    def result(self) -> str:
        text = "".join(self.out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip() + "\n"


def to_markdown(body: str) -> str:
    p = ToMarkdown()
    p.feed(body or "")
    p.close()
    return p.result()


def one_line(s) -> str:
    return " ".join(str(s or "").split())


def article_file(a: dict) -> str:
    slug = a["slug"]
    head = [f"# {one_line(a.get('title')) or slug}", "", f"Web address: {HELP_SITE}/{slug}"]
    if a.get("category"):
        head.append(f"Category: {one_line(a['category'])}")
    if a.get("level"):
        head.append(f"Level: {one_line(a['level'])}")
    if a.get("youtube_url"):
        head.append(f"Video: {one_line(a['youtube_url'])}")
    if a.get("updated_at"):
        head.append(f"Updated: {str(a['updated_at'])[:10]}")
    if a.get("description"):
        head += ["", one_line(a["description"])]
    return "\n".join(head) + "\n\n" + to_markdown(a.get("article_body") or "")


def help_readme(articles: list[dict]) -> str:
    """The README.md that lists every article, grouped by category. `articles` needs slug, title,
    description and category on each item (the help feed's list gives exactly those)."""
    by_category: dict[str, list[dict]] = {}
    for a in articles:
        by_category.setdefault(one_line(a.get("category")) or "Other", []).append(a)
    lines = [
        "# TrustPager help center",
        "",
        f"Every article from {HELP_SITE}, as plain files. Search them with grep.",
        "",
        "- `articles/<slug>.md` is one article. Its title is the first line and its web address is the third.",
        "- When you point a person at an article, give them the web address, not the file.",
        "",
        "Find things:",
        "",
        "    grep -ril \"invoice\" articles/ | head     which articles mention invoices",
        "    grep -h \"^# \" articles/*.md | sort       every article title",
        "",
        f"## Articles ({len(articles)})",
    ]
    for cat in sorted(by_category):
        lines += ["", f"### {cat}", ""]
        for a in sorted(by_category[cat], key=lambda x: one_line(x.get("title")).lower()):
            lines.append(f"- [{one_line(a.get('title'))}](articles/{a['slug']}.md): {one_line(a.get('description'))}")
    return "\n".join(lines) + "\n"
