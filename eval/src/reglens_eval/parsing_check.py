"""Parsing check: compare parsed paragraphs with hand-checked expectations (plan D2).

Each eval/parsing/*.toml file lists paragraphs someone checked against the official page:

    document_url = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566"
    checked_by = "your name"
    pages = "1-3, 12"

    [[paragraph]]
    para_no = "2(b)(i)"
    starts_with = "where applicable laws and regulations prohibit"
    heading_contains = "Applicability"   # optional
    is_table = false                      # optional

Metrics:
- number_accuracy: expected paragraphs found under exactly that number, with matching text
- heading_accuracy: of those, heading path contains the expected text
- table_accuracy: expectations marked is_table that were parsed as tables

Run:  uv run python -m reglens_eval.parsing_check [eval/parsing]
"""

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db import make_engine
from reglens_core.db.models import Document, Paragraph

# Quote style is not what this check measures: treat all quote marks alike.
QUOTES = str.maketrans({q: '"' for q in "‘’“”'"})


@dataclass(frozen=True)
class Parsed:
    para_no: str
    text: str
    heading_path: str | None
    is_table: bool


@dataclass
class CheckResult:
    name: str
    total: int = 0
    numbered: int = 0
    heading_checked: int = 0
    heading_ok: int = 0
    tables_expected: int = 0
    tables_ok: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def number_accuracy(self) -> float:
        return self.numbered / self.total if self.total else 0.0

    @property
    def heading_accuracy(self) -> float:
        return self.heading_ok / self.heading_checked if self.heading_checked else 1.0

    @property
    def table_accuracy(self) -> float:
        return self.tables_ok / self.tables_expected if self.tables_expected else 1.0

    def add(self, other: "CheckResult") -> None:
        for attr in ("total", "numbered", "heading_checked", "heading_ok", "tables_expected",
                     "tables_ok"):  # fmt: skip
            setattr(self, attr, getattr(self, attr) + getattr(other, attr))


def _norm(text: str) -> str:
    return " ".join(text.translate(QUOTES).split()).lower()


def score(name: str, expected: list[dict[str, Any]], parsed: list[Parsed]) -> CheckResult:
    by_no = {p.para_no: p for p in parsed}
    r = CheckResult(name)
    for e in expected:
        r.total += 1
        got = by_no.get(e["para_no"])
        if got is None:
            r.failures.append(f"{e['para_no']}: not found")
        elif not _norm(got.text).startswith(_norm(e["starts_with"])):
            r.failures.append(f"{e['para_no']}: text starts {got.text[:60]!r}")
        else:
            r.numbered += 1
            if "heading_contains" in e:
                r.heading_checked += 1
                if _norm(e["heading_contains"]) in _norm(got.heading_path or ""):
                    r.heading_ok += 1
                else:
                    r.failures.append(f"{e['para_no']}: heading {got.heading_path!r}")
        if e.get("is_table"):
            r.tables_expected += 1
            r.tables_ok += bool(got and got.is_table)
    return r


def load_parsed(factory: sessionmaker[Session], url: str) -> list[Parsed]:
    with factory() as s:
        doc_id = s.scalar(select(Document.id).where(Document.url == url))
        if doc_id is None:
            return []
        rows = s.execute(
            select(
                Paragraph.para_no, Paragraph.text, Paragraph.heading_path, Paragraph.is_table
            ).where(Paragraph.document_id == doc_id, Paragraph.effective_to.is_(None))
        ).all()
    return [Parsed(*row) for row in rows]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    folder = Path(args[0] if args else "eval/parsing")
    files = sorted(folder.glob("*.toml"))
    if not files:
        print(f"no checks in {folder}")
        return 1
    engine = make_engine()
    factory = sessionmaker(bind=engine)
    totals = CheckResult("TOTAL")
    try:
        for f in files:
            spec = tomllib.loads(f.read_text(encoding="utf-8"))
            parsed = load_parsed(factory, spec["document_url"])
            r = score(f.stem, spec.get("paragraph", []), parsed)
            if not parsed:
                r.failures.insert(0, "document not imported/parsed")
            print(
                f"{f.stem}: number {r.number_accuracy:.0%} ({r.numbered}/{r.total}), "
                f"heading {r.heading_accuracy:.0%}, tables {r.table_accuracy:.0%}"
            )
            for fail in r.failures:
                print(f"   x {fail}")
            totals.add(r)
    finally:
        engine.dispose()
    print(
        f"\nTOTAL: number {totals.number_accuracy:.1%} ({totals.numbered}/{totals.total}), "
        f"heading {totals.heading_accuracy:.1%}, tables {totals.table_accuracy:.1%}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
