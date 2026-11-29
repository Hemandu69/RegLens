"""Source-independent units the assembler works on.

Both the HTML and the PDF readers turn a document into a flat stream of Blocks. Keeping the
numbering logic in one place (assemble.py) means HTML and PDF produce the same paragraph IDs.
"""

import datetime as dt
from dataclasses import dataclass, field
from typing import Literal

BlockKind = Literal["heading", "text", "item", "table", "list_start", "list_end"]


@dataclass
class Footnote:
    key: str  # anchor id (HTML) or marker (PDF)
    marker: str  # the number shown in the text
    text: str
    links: list[str] = field(default_factory=list)
    date: dt.date | None = None  # last date mentioned, e.g. "Amended vide ... dated May 4, 2023"

    def as_json(self) -> dict[str, object]:
        return {
            "marker": self.marker,
            "text": self.text,
            "links": self.links,
            "date": self.date.isoformat() if self.date else None,
        }


@dataclass
class Block:
    kind: BlockKind
    text: str = ""
    label: str | None = None  # items: "a", "iv", "5.2"; known when it comes from an HTML <ol>
    label_kind: str | None = None  # decimal | alpha | roman | upper | num
    label_style: str = "paren"  # paren | dot | close | list
    rows: list[list[str]] | None = None  # tables
    page: int | None = None
    footnote_keys: list[str] = field(default_factory=list)
    from_list: bool = False  # an <ol> item: siblings replace each other at the list's level
