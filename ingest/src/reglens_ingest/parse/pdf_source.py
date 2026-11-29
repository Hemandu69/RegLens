"""RBI PDFs -> Blocks. PyMuPDF for text (with font size, bold, position), pdfplumber for tables.

Steps per document:
1. Read every line with its font size, boldness and position.
2. Drop running headers/footers: lines near the top/bottom edge whose text (digits masked)
   repeats on many pages, plus bare page numbers.
3. Footnotes: small-font lines in the bottom part of a page that start with a number.
   Superscript numbers in body text become footnote markers.
4. Tables: pdfplumber finds them; lines inside a table area are skipped and the table is
   emitted once, at its position in reading order.
5. Lines are joined into blocks; a new block starts at a label ("5.2", "(a)"), a heading,
   or a vertical gap. Hyphenated line breaks are joined.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pymupdf

from reglens_ingest.parse.blocks import Block, Footnote
from reglens_ingest.parse.numbering import parse_heading_label, parse_label, parse_structural

EDGE = 0.08  # top/bottom share of the page where running headers/footers live
FOOTNOTE_ZONE = 0.70  # footnotes live below this share of the page height
PAGE_NUMBER = re.compile(r"^\s*(page\s*)?[-–]?\s*\d{1,4}\s*[-–]?\s*((of|/)\s*\d{1,4})?\s*$", re.I)
FOOTNOTE_START = re.compile(r"^(?P<marker>\d{1,3})\s*(?P<text>\S.*)$")
BOLD_FLAG = 16
SUPERSCRIPT_FLAG = 1


@dataclass
class _Line:
    page: int
    y0: float
    y1: float
    x0: float
    text: str
    size: float
    bold: bool
    page_height: float
    markers: list[str] = field(default_factory=list)


def _read_lines(doc: pymupdf.Document) -> list[_Line]:
    lines: list[_Line] = []
    for pno, page in enumerate(doc, start=1):
        height = page.rect.height
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                body = [s for s in spans if not s["flags"] & SUPERSCRIPT_FLAG] or spans
                markers = [
                    s["text"].strip()
                    for s in spans
                    if s["flags"] & SUPERSCRIPT_FLAG and s["text"].strip().isdigit()
                ]
                text = "".join(
                    s["text"]
                    for s in spans
                    if not (s["flags"] & SUPERSCRIPT_FLAG and s["text"].strip().isdigit())
                )
                chars = sum(len(s["text"]) for s in body)
                size = sum(s["size"] * len(s["text"]) for s in body) / max(chars, 1)
                bold = sum(len(s["text"]) for s in body if s["flags"] & BOLD_FLAG) > chars / 2
                x0, y0, _, y1 = line["bbox"]
                lines.append(_Line(pno, y0, y1, x0, text.strip(), size, bold, height, markers))
    return lines


def _body_size(lines: list[_Line]) -> float:
    sizes: Counter[float] = Counter()
    for ln in lines:
        sizes[round(ln.size, 1)] += len(ln.text)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _drop_running_lines(lines: list[_Line], pages: int) -> list[_Line]:
    def edge(ln: _Line) -> bool:
        return ln.y0 < ln.page_height * EDGE or ln.y1 > ln.page_height * (1 - EDGE)

    def key(ln: _Line) -> str:
        return re.sub(r"\d+", "#", ln.text.lower()).strip()

    counts = Counter(key(ln) for ln in lines if edge(ln))
    threshold = max(2, int(pages * 0.4))
    return [
        ln
        for ln in lines
        if not (edge(ln) and (counts[key(ln)] >= threshold or PAGE_NUMBER.match(ln.text)))
    ]


def _split_footnotes(
    lines: list[_Line], body_size: float
) -> tuple[list[_Line], dict[str, Footnote]]:
    body: list[_Line] = []
    notes: dict[str, Footnote] = {}
    current: Footnote | None = None
    for ln in lines:
        in_zone = ln.y0 > ln.page_height * FOOTNOTE_ZONE and ln.size <= body_size - 1.5
        if in_zone:
            m = FOOTNOTE_START.match(ln.text)
            if m or ln.markers:
                marker = m.group("marker") if m else ln.markers[0]
                text = m.group("text") if m else ln.text
                current = notes[marker] = Footnote(key=marker, marker=marker, text=text)
                continue
            if current is not None:
                current.text = f"{current.text} {ln.text}"
                continue
        current = None
        body.append(ln)
    return body, notes


@dataclass
class _Table:
    page: int
    top: float
    bottom: float
    x0: float
    x1: float
    rows: list[list[str]]
    emitted: bool = False


def _read_tables(path: Path) -> list[_Table]:
    tables: list[_Table] = []
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            for t in page.find_tables():
                rows = [[" ".join((c or "").split()) for c in row] for row in t.extract()]
                rows = [r for r in rows if any(r)]
                if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                    x0, top, x1, bottom = t.bbox
                    tables.append(_Table(pno, top, bottom, x0, x1, rows))
    return tables


def _in_table(ln: _Line, tables: list[_Table]) -> _Table | None:
    for t in tables:
        if t.page == ln.page and t.top - 1 <= ln.y0 and ln.y1 <= t.bottom + 1:
            return t
    return None


def _is_heading(ln: _Line, body_size: float) -> bool:
    if len(ln.text) > 150:
        return False
    if parse_structural(ln.text):
        return True
    if ln.size >= body_size + 1.5:
        return True
    if ln.bold and not ln.text.endswith((".", ";", ",")):
        return True
    return ln.bold and (label := parse_heading_label(ln.text)) is not None and len(label.rest) < 80


def _join(a: str, b: str) -> str:
    if a.endswith("-") and b[:1].islower():
        return a[:-1] + b
    return f"{a} {b}"


def pdf_blocks(path: Path) -> tuple[list[Block], dict[str, Footnote], list[str]]:
    warnings: list[str] = []
    with pymupdf.open(path) as doc:
        pages = doc.page_count
        lines = _read_lines(doc)
    if not lines:
        return [], {}, ["no text layer: the PDF may be scanned (OCR needed)"]

    body_size = _body_size(lines)
    lines = _drop_running_lines(lines, pages)
    lines, footnotes = _split_footnotes(lines, body_size)
    tables = _read_tables(path)

    blocks: list[Block] = []
    current: Block | None = None
    prev: _Line | None = None

    def flush() -> None:
        nonlocal current
        if current is not None and current.text.strip():
            blocks.append(current)
        current = None

    for ln in lines:
        if (table := _in_table(ln, tables)) is not None:
            if not table.emitted:
                flush()
                blocks.append(Block("table", rows=table.rows, page=table.page))
                table.emitted = True
            prev = None
            continue

        heading = _is_heading(ln, body_size)
        gap = prev is not None and (
            ln.page != prev.page or ln.y0 - prev.y1 > (prev.y1 - prev.y0) * 0.9
        )
        starts_label = parse_label(ln.text) is not None

        if heading:
            # consecutive heading lines ("CHAPTER I" / "PRELIMINARY") form one heading
            if current is not None and current.kind == "heading" and not gap:
                current.text = f"{current.text} {ln.text}"
            else:
                flush()
                current = Block("heading", ln.text, page=ln.page)
        elif current is None or current.kind == "heading" or starts_label or gap:
            flush()
            current = Block("text", ln.text, page=ln.page)
        else:
            current.text = _join(current.text, ln.text)
        assert current is not None
        current.footnote_keys.extend(ln.markers)
        prev = ln
    flush()

    for t in tables:
        if not t.emitted:
            warnings.append(f"table on page {t.page} had no text lines in reading order")
    for key in footnotes:
        if not any(key in b.footnote_keys for b in blocks):
            warnings.append(f"footnote {key} has no marker in the text")
    return blocks, footnotes, warnings
