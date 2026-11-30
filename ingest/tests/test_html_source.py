"""HTML reader on a synthetic page that reproduces the quirks of RBI master directions."""

from datetime import date

from reglens_ingest.parse.assemble import assemble
from reglens_ingest.parse.html_source import html_blocks

PAGE = """
<html><body><table class="tablebg"><tr class="tablecontent2"><td>
<table><tr><td>
  <p class="head">RBI/DBR/2015-16/18<br/>Master Direction DBR.AML.BC.No.81/14.01.001/2015-16</p>
  <p align="right" class="head">February 25, 2016</p>
  <table><tr><td class="head">Contents</td></tr>
    <tr><td><a href="#1">CHAPTER I</a></td></tr><tr><td><a href="#2">Annex I</a></td></tr>
  </table>
  <p>In order to prevent banks from being used for money laundering ... {filler}</p>
  <p>2. Accordingly, in exercise of the powers ...</p>
  <p align="center" class="head"><a id="2"></a>CHAPTER I<br/> <a id="3"></a>PRELIMINARY</p>
  <p class="head">1. Short Title and Commencement.</p>
  <ol type="a">
    <li><p>These Directions shall be called the KYC Directions.</p></li>
    <li><span><sup title="Amended"><a class="links" href="#F2">3</a></sup>The FAQs may be
        accessed at the following link</span> <a href="https://rbi.org.in/faq">FAQ page</a>.</li>
  </ol>
  <p class="head">3. Definitions</p>
  <p>(a) Terms bearing meaning assigned in the Act:</p>
  <span><p>viii. “Digital KYC” means capturing a live photo.</p></span>
  <span><p>ix. “Digital Signature” has the same meaning.</p></span>
  <p><span>xi “Group” – has the same meaning as in the Income-tax Act.</span></p>
  <p>xiv. “OVD” means the passport ... provided that,</p>
  <ol type="a"><li><p>where the customer submits Aadhaar ...</p></li>
    <li><p>where the OVD does not have updated address:</p>
      <ol type="i"><li><p>utility bill;</p></li><li><p>property tax receipt;</p></li></ol>
    </li></ol>
  <p>33A. For opening an account of an unincorporated association:</p>
  <ol type="a"><li><p>Resolution of the managing body</p></li></ol>
  <table border="1"><tr><td>Account type</td><td>Limit</td></tr>
    <tr><td>Small account</td><td>Rs 50,000</td></tr></table>
  <p align="center" class="head">Annex I</p>
  <p>1. Digital KYC process</p>
  <p class="footnote"><a id="F2"></a><sup>3</sup> Amended vide
    <a href="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12549&amp;Mode=0">circular
    DOR.AML.REC.44 dated October 17, 2023</a>.</p>
</td></tr></table>
</td></tr></table></body></html>
""".replace("{filler}", "background text " * 140).encode()  # > 2000 chars: a full-text page


def _parse():
    blocks, notes = html_blocks(PAGE)
    return assemble(blocks, notes), notes


def test_structure_numbers_and_heading_paths() -> None:
    out, _ = _parse()
    by_no = {p.para_no: p for p in out.paragraphs}
    expected = ["preamble-p1", "preamble-2", "1(a)", "1(b)", "3(a)", "3(a)(viii)", "3(a)(ix)",
                "3(a)(xi)", "3(a)(xiv)", "3(a)(xiv)(a)", "3(a)(xiv)(b)", "3(a)(xiv)(b)(i)",
                "3(a)(xiv)(b)(ii)", "33A", "33A(a)", "33A/table-1", "Annex I-1"]  # fmt: skip
    assert [p.para_no for p in out.paragraphs] == expected
    assert by_no["1(a)"].heading_path == "Chapter I: PRELIMINARY > 1 Short Title and Commencement."
    assert by_no["3(a)(xiv)(b)(i)"].text == "utility bill;"


def test_contents_table_and_front_matter_are_skipped() -> None:
    out, _ = _parse()
    text = " ".join(p.text for p in out.paragraphs)
    assert "Contents" not in text and "RBI/DBR/2015-16/18" not in text


def test_span_wrapped_paragraphs_stay_separate() -> None:
    out, _ = _parse()
    by_no = {p.para_no: p for p in out.paragraphs}
    assert "Digital Signature" not in by_no["3(a)(viii)"].text


def test_inline_links_stay_in_the_sentence_and_footnotes_attach() -> None:
    out, notes = _parse()
    item = next(p for p in out.paragraphs if p.para_no == "1(b)")
    assert item.text == "The FAQs may be accessed at the following link FAQ page."
    assert [f.marker for f in item.footnotes] == ["3"]
    note = notes["F2"]
    assert note.date == date(2023, 10, 17)
    assert note.links == ["https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12549&Mode=0"]
    assert "Amended vide" in note.text


def test_data_tables_keep_rows() -> None:
    out, _ = _parse()
    table = next(p for p in out.paragraphs if p.is_table)
    assert table.table_data == [["Account type", "Limit"], ["Small account", "Rs 50,000"]]


RBI_2025_DEFINITIONS = """<html><body><table class="tablebg"><tr><td>
<p class="head">CHAPTER I<br/>PRELIMINARY</p>
<p>5. In these Directions, unless the context otherwise requires, the following meanings are
assigned to the terms herein:</p>
<p>(1) Terms bearing meaning assigned in terms of the Act:</p>
<p>(i) <span class="head">'Aadhaar number'</span> shall have the meaning assigned to it in
clause (a) of section 2 of the Aadhaar Act, 2016.</p>
<p>(ii) <span class="head">'Act'</span> and <span class="head">'Rules'</span> mean the
Prevention of Money-Laundering Act, 2002 and its Rules.</p>
<p>(iii) <span class="head">'Beneficial Owner (BO)'</span>:</p>
<p>(a) Where the customer is a company, the beneficial owner is the natural person.</p>
<p>(2) Unless the context otherwise requires, terms shall bear the meanings below:</p>
<p>(i) <span class="head">'Customer'</span> means a person engaged in a financial
transaction with an NBFC.</p>
<p>6. Know Your Customer Policy.</p>
</td></tr></table></body></html>"""


def test_definitions_with_highlighted_terms_keep_their_numbers_and_text() -> None:
    blocks, notes = html_blocks(RBI_2025_DEFINITIONS.encode())
    out = assemble(blocks, notes)
    paras = {p.para_no: p for p in out.paragraphs}
    assert "#2" not in "".join(paras)  # the two definition lists don't collide
    assert "5(1)(ii)" in paras and "'Act' and 'Rules' mean" in paras["5(1)(ii)"].text
    assert "Aadhaar Act" in paras["5(1)(i)"].text
    assert "5(1)(iii)(a)" in paras  # a highlighted title alone is still a heading
    assert "5(2)(i)" in paras and "financial transaction" in paras["5(2)(i)"].text
    assert "6" in paras
