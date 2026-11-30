"""RBI HTML pages (master directions, older circulars) -> Blocks.

Observed markup (KYC Master Direction, Nov 2026):
- body text lives in `table.tablebg tr.tablecontent2`
- headings are `p.head` / `span.head`; "CHAPTER I<br/>PRELIMINARY" splits number and title
- clauses are `<ol type="a|i">` lists (numbers are rendered by the browser, not in the text)
- footnote markers are `<sup><a href="#F2">3</a></sup>`; footnotes are `p.footnote` with
  `<a id="F2">`, and they record amendments ("Amended vide circular ... dated ...")
- a "Contents" table of in-page links comes first and must be skipped
"""

import re
from datetime import date, datetime

from bs4 import BeautifulSoup, NavigableString, Tag

from reglens_ingest.detail import LONG_DATE
from reglens_ingest.parse.blocks import Block, Footnote
from reglens_ingest.parse.numbering import list_label, parse_label

BLOCK_TAGS = {"p", "div", "ol", "ul", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6",
              "center", "blockquote", "hr", "br", "tr", "td", "th", "tbody", "thead",
              "section", "article"}  # fmt: skip
SKIP_TAGS = {"script", "style", "noscript", "img"}


def _decode(html: bytes) -> str:
    try:
        return html.decode("utf-8")
    except UnicodeDecodeError:
        return html.decode("cp1252", errors="replace")


def _footnote_key(tag: Tag) -> str | None:
    """`<sup><a href="#F2">3</a></sup>` -> "F2"."""
    a = tag.find("a", href=True) if tag.name != "a" else tag
    href = str(a["href"]) if isinstance(a, Tag) and a.has_attr("href") else ""
    return href[1:] if href.startswith("#") else None


class _Inline:
    """Collects inline text and footnote markers, skipping footnote <sup> numbers."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.keys: list[str] = []

    def add(self, node: object) -> None:
        if isinstance(node, NavigableString):
            # In HTML a newline in the source is just whitespace; only <br> breaks a line.
            self.parts.append(re.sub(r"\s+", " ", str(node)))
        elif isinstance(node, Tag):
            if node.name in SKIP_TAGS:
                return
            if node.name == "sup" and (key := _footnote_key(node)):
                self.keys.append(key)
                return
            if node.name == "br":
                self.parts.append("\n")
                return
            for child in node.children:
                self.add(child)

    @property
    def text(self) -> str:
        return "".join(self.parts).strip()

    def take(self) -> tuple[str, list[str]]:
        text, keys = self.text, self.keys
        self.parts, self.keys = [], []
        return text, keys


def _is_heading(tag: Tag) -> bool:
    classes = tag.get("class") or []
    if "head" in classes or tag.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return True
    heads = tag.find_all(class_="head", recursive=False)
    total = len(" ".join(tag.get_text(" ").split()))
    if not heads or total >= 200:
        return False
    # A heading is (nearly) all highlighted: "(iv) <b>'Beneficial Owner (BO)'</b>:". A
    # sentence with a highlighted term in it is a definition, i.e. text: "(ii) <b>'Act'</b>
    # and <b>'Rules'</b> mean the Prevention of Money-Laundering Act, 2002 and ...".
    highlighted = sum(len(" ".join(h.get_text(" ").split())) for h in heads)
    return total - highlighted <= max(12, highlighted // 2)


def _is_toc(table: Tag) -> bool:
    links = table.find_all("a", href=True)
    if not links:
        return False
    internal = sum(1 for a in links if str(a["href"]).startswith("#"))
    return internal / len(links) > 0.6 or "contents" in table.get_text(" ", strip=True)[:40].lower()


def _is_layout(table: Tag) -> bool:
    """Tables used for page layout hold headings, lists or many paragraphs in a cell."""
    for td in table.find_all(["td", "th"]):
        if td.find_parent("table") is not table:
            continue
        if td.find(["ol", "table"]) or td.find(class_="head") or len(td.find_all("p")) > 6:
            return True
    return False


def _table_rows(table: Tag) -> list[list[str]]:
    rows = []
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue  # nested table rows belong to the nested table
        cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all(["td", "th"])]
        if any(cells):
            rows.append(cells)
    return rows


class HtmlReader:
    def __init__(self) -> None:
        self.blocks: list[Block] = []

    def emit(self, kind: str, text: str = "", keys: list[str] | None = None, **kw: object) -> None:
        self.blocks.append(Block(kind, text, footnote_keys=keys or [], **kw))  # type: ignore[arg-type]

    def walk(self, node: Tag) -> None:
        self.walk_nodes(list(node.children))

    def walk_nodes(self, nodes: list[object]) -> None:
        inline = _Inline()
        for child in nodes:
            if isinstance(child, Tag) and (
                child.name in BLOCK_TAGS or _is_heading(child) or child.find(BLOCK_TAGS - {"br"})
            ):
                self._flush(inline)
                self._block(child)  # includes <span><p>..</p></span> wrappers
            else:
                inline.add(child)
        self._flush(inline)

    def _flush(self, inline: _Inline) -> None:
        text, keys = inline.take()
        if text:
            self.emit("text", text, keys)

    def _block(self, tag: Tag) -> None:
        if tag.name in SKIP_TAGS or tag.name in {"hr", "br"}:
            return
        if tag.name == "table" and _is_layout(tag):
            self.walk(tag)
            return
        if tag.name == "table":
            if not _is_toc(tag) and (rows := _table_rows(tag)):
                inline = _Inline()
                inline.add(tag)
                self.emit("table", "", inline.keys, rows=rows)
            return
        if _is_heading(tag):
            inline = _Inline()
            inline.add(tag)
            text, keys = inline.take()
            self.emit("heading", " ".join(text.split()), keys)
            return
        if tag.name == "ol":
            self._ordered_list(tag)
            return
        if tag.name == "ul":
            for li in tag.find_all("li", recursive=False):
                inline = _Inline()
                inline.add(li)
                text, keys = inline.take()
                if text:
                    self.emit("text", f"• {text}", keys)
            return
        if tag.name == "p" and not tag.find(BLOCK_TAGS - {"br"}):
            inline = _Inline()
            inline.add(tag)
            text, keys = inline.take()
            if text:
                self.emit("text", text, keys)
            return
        self.walk(tag)  # div/center/p-with-blocks: look inside

    def _ordered_list(self, ol: Tag) -> None:
        list_type = ol.get("type")
        start = int(str(ol.get("start"))) if str(ol.get("start", "")).isdigit() else 1
        self.emit("list_start")
        index = start - 1
        for li in ol.find_all("li", recursive=False):
            index = int(str(li["value"])) if str(li.get("value", "")).isdigit() else index + 1
            kind, label = list_label(str(list_type) if list_type else None, index)
            if list_type is None and parse_label(li.get_text(" ", strip=True)) is not None:
                self._list_item(li, None, None)  # <ol> without type: the text has the label
            else:
                self._list_item(li, kind, label)
        self.emit("list_end")

    def _list_item(self, li: Tag, kind: str | None, label: str | None) -> None:
        inline = _Inline()
        children = list(li.children)
        i = 0
        # The item's own text: leading inline content, or the first <p> if it opens the item.
        while i < len(children):
            child = children[i]
            if isinstance(child, Tag) and (child.name in BLOCK_TAGS or _is_heading(child)):
                if child.name == "p" and not inline.text and not child.find(BLOCK_TAGS - {"br"}):
                    inline.add(child)
                    i += 1
                break
            inline.add(child)
            i += 1
        text, keys = inline.take()
        self.emit("item", text, keys, label=label, label_kind=kind, label_style="list",
                  from_list=True)  # fmt: skip
        self.walk_nodes(children[i:])  # the item's remaining paragraphs and nested lists


def _last_date(text: str) -> date | None:
    matches = list(LONG_DATE.finditer(text))
    if not matches:
        return None
    month, day, year = matches[-1].groups()
    try:
        return datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date()
    except ValueError:
        return None


def read_footnotes(root: Tag) -> dict[str, Footnote]:
    notes: dict[str, Footnote] = {}
    for p in root.select("p.footnote"):
        anchor = p.find("a", id=True)
        sup = p.find("sup")
        marker = sup.get_text(strip=True) if sup else ""
        if sup:
            sup.extract()
        if anchor:
            anchor.extract()  # leave the rest of the text intact
        text = " ".join(p.get_text(" ", strip=True).split())
        links = [str(a["href"]) for a in p.find_all("a", href=True)]
        when = _last_date(text)
        key = str(anchor["id"]) if anchor else marker
        notes[key] = Footnote(key=key, marker=marker, text=text, links=links, date=when)
        p.decompose()
    return notes


def html_blocks(html: bytes) -> tuple[list[Block], dict[str, Footnote]]:
    soup = BeautifulSoup(_decode(html), "lxml")
    root = soup.select_one("table.tablebg tr.tablecontent2") or soup.body or soup
    footnotes = read_footnotes(root)
    reader = HtmlReader()
    reader.walk(root)
    return reader.blocks, footnotes


def body_text_length(html: bytes) -> int:
    soup = BeautifulSoup(_decode(html), "lxml")
    root = soup.select_one("table.tablebg tr.tablecontent2")
    return len(root.get_text(" ", strip=True)) if root else 0
