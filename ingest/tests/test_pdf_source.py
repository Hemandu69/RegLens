"""PDF reader on a generated 3-page RBI-style PDF."""

from pathlib import Path

import pymupdf
import pytest

from reglens_ingest.parse.assemble import assemble
from reglens_ingest.parse.pdf_source import pdf_blocks

BODY = 10
BOLD = "hebo"  # Helvetica-Bold
REG = "helv"


def _write(page: pymupdf.Page, y: float, text: str, size: float = BODY, font: str = REG) -> None:
    page.insert_text((72, y), text, fontsize=size, fontname=font)


def make_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    for n in range(1, 4):
        page = doc.new_page(width=595, height=842)
        _write(page, 30, "RBI/2026-27/88  Reserve Bank of India", size=8)  # running header
        _write(page, 820, f"Page {n} of 3", size=8)  # running footer
        if n == 1:
            _write(page, 100, "CHAPTER I", size=12, font=BOLD)
            _write(page, 116, "PRELIMINARY", size=12, font=BOLD)
            _write(page, 150, "1. These Directions shall be called the Test Directions, 2026.")
            _write(page, 175, "2. Regulated entities shall maintain records of every trans-")
            _write(page, 188, "action for five years.")
            # superscript-style footnote marker isn't easy to emit; use the zone instead
            _write(page, 740, "1 Amended vide circular DOR.X.1 dated May 4, 2023.", size=7)
        if n == 2:
            _write(page, 100, "(a) the customer is an individual;")
            _write(page, 125, "(b) the customer is a company:")
            _write(page, 150, "(i) the board resolution;")
            _write(page, 175, "(ii) the PAN of the company.")
            # a ruled 2x2 table
            x0, y0, x1, y1, ym, xm = 72, 220, 372, 280, 250, 222
            for y in (y0, ym, y1):
                page.draw_line((x0, y), (x1, y))
            for x in (x0, xm, x1):
                page.draw_line((x, y0), (x, y1))
            _write(page, y0 + 20, "Account type", size=9)
            page.insert_text((xm + 5, y0 + 20), "Limit", fontsize=9)
            _write(page, ym + 20, "Small", size=9)
            page.insert_text((xm + 5, ym + 20), "50,000", fontsize=9)
        if n == 3:
            _write(page, 100, "Annex I", size=12, font=BOLD)
            _write(page, 130, "1. Process for Digital KYC.")
    doc.save(path)
    doc.close()
    return path


@pytest.fixture(scope="module")
def parsed(tmp_path_factory: pytest.TempPathFactory):
    path = make_pdf(tmp_path_factory.mktemp("pdf") / "test.pdf")
    blocks, notes, warnings = pdf_blocks(path)
    return assemble(blocks, notes), notes, warnings


def test_numbers_headings_and_annex(parsed) -> None:
    out, _, _ = parsed
    nos = [p.para_no for p in out.paragraphs]
    assert nos[:2] == ["1", "2"]
    assert "2(a)" in nos and "2(b)(ii)" in nos and "Annex I-1" in nos
    first = out.paragraphs[0]
    assert first.heading_path == "Chapter I: PRELIMINARY" and first.page == 1


def test_running_headers_footers_dropped_and_hyphens_joined(parsed) -> None:
    out, _, _ = parsed
    text = " ".join(p.text for p in out.paragraphs)
    assert "Page 1 of 3" not in text and "Reserve Bank of India" not in text
    two = next(p for p in out.paragraphs if p.para_no == "2")
    assert "every transaction for five years" in two.text


def test_footnotes_are_separated_from_body(parsed) -> None:
    out, notes, _ = parsed
    assert "1" in notes and "May 4, 2023" in notes["1"].text
    assert all("Amended vide" not in p.text for p in out.paragraphs)


def test_tables_are_extracted(parsed) -> None:
    out, _, _ = parsed
    tables = [p for p in out.paragraphs if p.is_table]
    assert len(tables) == 1
    assert tables[0].table_data == [["Account type", "Limit"], ["Small", "50,000"]]
    text = " ".join(p.text for p in out.paragraphs if not p.is_table)
    assert "Account type" not in text  # table text isn't duplicated as body text
