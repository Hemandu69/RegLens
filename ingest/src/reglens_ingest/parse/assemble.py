"""Turn a Block stream into paragraphs with official numbers and heading paths.

How numbering works (the part to explain in an interview):

- A stack holds the open labels, e.g. [3, (b), (xiv)] for "3(b)(xiv)".
- A dotted number (5.2.1) pops back to its parent depth: 5.2.1 sits under 5.2, 5.3 replaces 5.2.
- Any other label kind (alpha, roman, upper, num) replaces the open label of the same kind,
  or nests below the current one if that kind isn't open yet. This adapts to whatever order a
  document uses ((a) > (i) or (i) > (a)) without hard-coding it.
- "(i)" is ambiguous: it's the letter i if the open alpha label is (h), otherwise roman one.
  Same for (v) after (u), (x) after (w).
- HTML <ol> lists carry their structure explicitly: items of one list are siblings, and the
  list's end closes them, so text after a list goes back to the list's owner.
- CHAPTER / Part / Annex headings reset the stack. Paragraph numbers in RBI directions run on
  across chapters, so the chapter goes into the heading path, not the number. Annexes restart
  their numbering, so their paragraphs get a prefix: "Annex I-2(a)".
- Text with no label continues the open paragraph. With nothing open it becomes its own
  paragraph: "preamble-1", or "Chapter II-p1" inside a chapter.
"""

from dataclasses import dataclass, field

from reglens_ingest.parse.blocks import Block, Footnote
from reglens_ingest.parse.numbering import (
    Label,
    Structural,
    is_roman,
    parse_heading_label,
    parse_label,
    parse_structural,
    previous_letter,
)


@dataclass
class ParsedParagraph:
    para_no: str
    heading_path: str | None
    text: str
    position: int = 0
    page: int | None = None
    is_table: bool = False
    table_data: list[list[str]] | None = None
    footnote_keys: list[str] = field(default_factory=list)
    footnotes: list[Footnote] = field(default_factory=list)


@dataclass
class _Node:
    kind: str
    label: str
    style: str
    title: str | None
    para: ParsedParagraph
    tables: int = 0

    @property
    def depth(self) -> int:
        return self.label.count(".") + 1


@dataclass
class ParseOutput:
    paragraphs: list[ParsedParagraph]
    warnings: list[str]


class Assembler:
    def __init__(self, footnotes: dict[str, Footnote] | None = None) -> None:
        self.footnotes = footnotes or {}
        self.chapter: Structural | None = None
        self.part: Structural | None = None
        self.annex: Structural | None = None
        self.subheading: str | None = None
        self.stack: list[_Node] = []
        self.list_floors: list[int] = []
        self.paragraphs: list[ParsedParagraph] = []
        self.used: dict[str, int] = {}
        self.unnumbered: dict[str, int] = {}
        self.top_tables = 0
        self.started = False  # front matter (ref no, date, title) comes before structure
        self.seen_structural = False  # numbering before the first CHAPTER is "preamble-N"
        self.warnings: list[str] = []

    # --------------------------------------------------------------- public

    def feed(self, blocks: list[Block]) -> ParseOutput:
        for b in blocks:
            getattr(self, f"_on_{b.kind}")(b)
        return self.finish()

    def finish(self) -> ParseOutput:
        kept = []
        for p in self.paragraphs:
            p.text = _clean(p.text)
            if not p.text and not p.is_table:
                continue  # pure headings: their title lives in children's heading_path
            p.footnotes = [self.footnotes[k] for k in dict.fromkeys(p.footnote_keys)
                           if k in self.footnotes]  # fmt: skip
            missing = [k for k in p.footnote_keys if k not in self.footnotes]
            if missing:
                self.warnings.append(f"{p.para_no}: footnote(s) not found: {missing}")
            kept.append(p)
        if not self.seen_structural:
            _drop_preamble_prefix(kept)
        for i, p in enumerate(kept):
            p.position = i
        return ParseOutput(kept, self.warnings)

    # --------------------------------------------------------------- events

    def _on_heading(self, b: Block) -> None:
        text = _clean(b.text)
        if not text:
            return
        if s := parse_structural(text):
            self.started = True
            # Only a CHAPTER or Part ends a preamble. Annexes number themselves ("Annex I-2"),
            # so a document with annexes but no chapters keeps its body numbers as they are.
            if s.kind in ("chapter", "part"):
                self.seen_structural = True
            self.stack.clear()
            self.list_floors.clear()
            self.subheading = None
            if s.kind == "chapter":
                self.chapter, self.part, self.annex = s, None, None
            elif s.kind == "part":
                self.part = s
            else:
                self.chapter, self.part, self.annex = None, None, s
            return
        label = parse_heading_label(text)
        if label and label.kind == "decimal":
            self.started = True
            self._open(label.kind, label.label, b, title=label.rest, style=label.style)
            return
        if not self.started:
            return  # front matter: ref no, date, document title, "Contents"
        if label and any(
            n.kind == self._disambiguate(label.kind, label.label, label.style)
            and n.style == label.style
            for n in self.stack
            if n.kind != "decimal"
        ):
            # A sibling of an open list item that only looks like a heading, e.g. RBI's 2025
            # definitions: "(1) Terms ...:" then "(i) <b>'Aadhaar number'</b> ...". It
            # continues that list (5(1)(ii)), like a plain item would.
            self.started = True
            self._open(label.kind, label.label, b, title=label.rest, style=label.style)
            return
        if label:  # a bold "(a) Something" line: a labelled heading starts a new branch
            while self.stack and self.stack[-1].kind != "decimal":  # directly under "18."
                self.stack.pop()
            self._open(label.kind, label.label, b, title=label.rest, style=label.style)
            return
        if any(n.kind == "decimal" for n in self.stack):
            # e.g. "Explanation" or "General" inside paragraph 64: keep 64 open, add the
            # heading to the path only.
            while self.stack and self.stack[-1].kind != "decimal":
                self.stack.pop()
            self._open("sub", text, b, title=text, style="sub")
            return
        self.subheading = text
        self.stack.clear()
        self.list_floors.clear()

    def _on_text(self, b: Block) -> None:
        label = parse_label(b.text)
        if label and label.rest:
            self._on_item(Block("item", label.rest, label.label, label.kind, label.style,
                                page=b.page, footnote_keys=b.footnote_keys))  # fmt: skip
            return
        text = _clean(b.text)
        if not text:
            return
        if _looks_like_heading(text):
            self._on_heading(Block("heading", text, page=b.page, footnote_keys=b.footnote_keys))
            return
        if self.stack:
            self._append(self.stack[-1].para, text, b)
            return
        self.started = True
        scope = self.annex or self.part or self.chapter
        base = scope.prefix if scope else "preamble"
        n = self.unnumbered[base] = self.unnumbered.get(base, 0) + 1
        para = self._new_para(f"{base}-p{n}", b)
        self._append(para, text, b)

    def _on_item(self, b: Block) -> None:
        self.started = True
        kind, label, style = b.label_kind or "num", b.label or "?", b.label_style
        text = b.text
        # A list item without a known label (<ol> with no type) may carry one in its text.
        if b.label is None and (parsed := parse_label(text)) is not None:
            kind, label, text, style = parsed.kind, parsed.label, parsed.rest, parsed.style
        if self.list_floors and b.from_list:
            del self.stack[self.list_floors[-1] :]  # siblings in one <ol>
        node = self._open(kind, label, b, style=style)
        self._append(node.para, text, b)

    def _on_list_start(self, _: Block) -> None:
        self.list_floors.append(len(self.stack))

    def _on_list_end(self, _: Block) -> None:
        if self.list_floors:
            del self.stack[self.list_floors.pop() :]

    def _on_table(self, b: Block) -> None:
        if not b.rows:
            return
        self.started = True
        if self.stack:
            owner = self.stack[-1]
            owner.tables += 1
            para_no = f"{owner.para.para_no}/table-{owner.tables}"
        else:
            self.top_tables += 1
            scope = self.annex or self.part or self.chapter
            para_no = f"{scope.prefix if scope else 'doc'}/table-{self.top_tables}"
        para = self._new_para(para_no, b, heading=self._heading_path(include_top=True))
        para.is_table = True
        para.table_data = b.rows
        para.text = "\n".join(" | ".join(cell for cell in row) for row in b.rows)
        para.footnote_keys.extend(b.footnote_keys)

    # --------------------------------------------------------------- internals

    def _open(
        self, kind: str, label: str, b: Block, title: str | None = None, style: str = "paren"
    ) -> _Node:
        kind = self._disambiguate(kind, label, style)
        floor = self.list_floors[-1] if self.list_floors else 0
        if kind == "decimal":
            depth = label.count(".") + 1
            while len(self.stack) > floor and not (
                self.stack[-1].kind == "decimal" and self.stack[-1].depth < depth
            ):
                self.stack.pop()
        else:
            for i in range(len(self.stack) - 1, floor - 1, -1):
                if self.stack[i].kind == kind and self.stack[i].style == style:
                    del self.stack[i:]
                    break
        heading = self._heading_path(include_top=True)
        node = _Node(kind, label, style, title, self._new_para("", b, heading=heading))
        self.stack.append(node)
        node.para.para_no = self._unique(self._para_no())
        return node

    def _disambiguate(self, kind: str, label: str, style: str) -> str:
        if kind == "roman" and len(label) == 1:
            for node in reversed(self.stack):
                if node.kind == "alpha" and node.style == style:
                    return "alpha" if previous_letter(label) == node.label else "roman"
        if kind == "alpha" and is_roman(label) and len(label) > 1:
            return "roman"
        return kind

    def _para_no(self) -> str:
        base = ""
        tail = ""
        for node in self.stack:
            if node.kind == "decimal":
                base, tail = node.label, ""
            elif node.kind != "sub":  # path-only headings don't change the number
                tail += f"({node.label})"
        number = base + tail
        if self.annex:
            return f"{self.annex.prefix}-{number}" if number else self.annex.prefix
        if not self.seen_structural:
            return f"preamble-{number}" if number else "preamble"
        return number or "?"

    def _heading_path(self, include_top: bool) -> str | None:
        parts: list[str] = []
        for s in (self.annex, self.chapter, self.part):
            if s:
                parts.append(s.display)
        if self.subheading:
            parts.append(self.subheading)
        nodes = self.stack if include_top else self.stack[:-1]
        for node in nodes:
            if node.kind == "sub":
                parts.append(node.title or node.label)
                continue
            label = node.label if node.kind == "decimal" else f"({node.label})"
            parts.append(f"{label} {node.title}".strip() if node.title else label)
        return " > ".join(parts) or None

    def _new_para(self, para_no: str, b: Block, heading: str | None = None) -> ParsedParagraph:
        para = ParsedParagraph(
            para_no=self._unique(para_no) if para_no else "",
            heading_path=heading if heading is not None else self._heading_path(include_top=True),
            text="",
            page=b.page,
        )
        self.paragraphs.append(para)
        return para

    def _append(self, para: ParsedParagraph, text: str, b: Block) -> None:
        para.text = f"{para.text}\n{text}" if para.text else text
        para.footnote_keys.extend(b.footnote_keys)
        if para.page is None:
            para.page = b.page

    def _unique(self, para_no: str) -> str:
        n = self.used.get(para_no, 0) + 1
        self.used[para_no] = n
        if n == 1:
            return para_no
        self.warnings.append(f"duplicate paragraph number {para_no!r} (stored as #{n})")
        return f"{para_no}#{n}"


def _drop_preamble_prefix(paragraphs: list[ParsedParagraph]) -> None:
    """A document with no CHAPTER / Part / Annex heading at all (e.g. the PPI master
    directions, numbered 1.1 ... 19.2 throughout) has no preamble to tell apart: its
    numbers are the official ones. "preamble-7.2" becomes "7.2"; front matter without a
    number ("preamble-p1") keeps its name. Clashes get the usual "#2" suffix, in order."""
    used: dict[str, int] = {}
    for p in paragraphs:
        name = p.para_no
        if name.startswith("preamble-") and name[len("preamble-") :][:1].isdigit():
            name = name[len("preamble-") :]
        base = name.split("#", 1)[0]
        n = used.get(base, 0) + 1
        used[base] = n
        p.para_no = base if n == 1 else f"{base}#{n}"


def _looks_like_heading(text: str) -> bool:
    """Short ALL-CAPS lines such as "INTRODUCTION" are headings even without heading markup."""
    letters = [c for c in text if c.isalpha()]
    return (
        len(text) <= 60
        and len(letters) >= 4
        and all(c.isupper() for c in letters)
        and not text.rstrip().endswith((".", ";", ","))
    )


def _clean(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def assemble(blocks: list[Block], footnotes: dict[str, Footnote] | None = None) -> ParseOutput:
    return Assembler(footnotes).feed(blocks)


__all__ = ["Label", "ParseOutput", "ParsedParagraph", "assemble"]
