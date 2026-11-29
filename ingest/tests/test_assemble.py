from reglens_ingest.parse.assemble import assemble
from reglens_ingest.parse.blocks import Block, Footnote


def H(text: str) -> Block:  # noqa: N802
    return Block("heading", text)


def T(text: str, *keys: str) -> Block:  # noqa: N802
    return Block("text", text, footnote_keys=list(keys))


def LI(kind: str, label: str, text: str) -> Block:  # noqa: N802
    return Block("item", text, label, kind, "list", from_list=True)


def numbers(blocks: list[Block]) -> list[str]:
    return [p.para_no for p in assemble(blocks).paragraphs]


def test_dotted_numbers_nest_and_pop() -> None:
    blocks = [H("CHAPTER I PRELIMINARY"), T("5. Scope"), T("5.1 First"), T("5.1.1 Deep"),
              T("5.2 Second"), T("6. Next"), T("(a) child of 6")]  # fmt: skip
    assert numbers(blocks) == ["5", "5.1", "5.1.1", "5.2", "6", "6(a)"]


def test_letter_i_after_h_is_alpha_not_roman() -> None:
    letters = [T(f"({c}) item {c}") for c in "abcdefghij"]
    out = numbers([H("CHAPTER I X"), T("3. Definitions"), *letters])
    assert out[-2:] == ["3(i)", "3(j)"]
    assert "3(h)(i)" not in out


def test_roman_under_alpha() -> None:
    out = numbers([H("CHAPTER I X"), T("2. Applicability"), T("(a) first"), T("(b) second"),
                   T("(i) roman one"), T("(ii) roman two"), T("(c) third")])  # fmt: skip
    assert out == ["2", "2(a)", "2(b)", "2(b)(i)", "2(b)(ii)", "2(c)"]


def test_label_styles_are_separate_levels() -> None:
    out = numbers([H("CHAPTER I X"), T("3. Definitions"), T("(a) Terms"), T("iv. Beneficial"),
                   T("a. company"), T("b. partnership"), T("v. Certified Copy")])  # fmt: skip
    assert out == ["3", "3(a)", "3(a)(iv)", "3(a)(iv)(a)", "3(a)(iv)(b)", "3(a)(v)"]


def test_html_lists_are_explicit_siblings_and_text_returns_to_owner() -> None:
    blocks = [H("CHAPTER I X"), H("1. Short Title"), Block("list_start"),
              LI("alpha", "a", "called the Directions"), Block("list_start"),
              LI("roman", "i", "nested"), Block("list_end"),
              LI("alpha", "b", "come into effect"), Block("list_end"),
              T("Provided that ...")]  # fmt: skip
    out = assemble(blocks).paragraphs
    # "Provided that" after the list belongs to the list's owner, section 1 (which had no
    # text of its own until then), not to the last item (b).
    assert [p.para_no for p in out] == ["1", "1(a)", "1(a)(i)", "1(b)"]
    assert out[0].text == "Provided that ..."
    assert out[-1].text == "come into effect"
    assert out[1].heading_path == "Chapter I: X > 1 Short Title"


def test_annexes_restart_numbering_with_prefix() -> None:
    out = numbers([H("CHAPTER I X"), T("1. Main"), H("Annex I"), T("1. In annex"),
                   T("(a) sub")])  # fmt: skip
    assert out == ["1", "Annex I-1", "Annex I-1(a)"]


def test_preamble_numbers_do_not_clash_with_chapter_numbers() -> None:
    out = numbers([T("In order to prevent ..."), T("2. Accordingly ..."), H("CHAPTER I X"),
                   T("2. Applicability")])  # fmt: skip
    assert out == ["preamble-p1", "preamble-2", "2"]


def test_labelled_heading_starts_new_branch_under_section() -> None:
    blocks = [H("CHAPTER VI X"), T("18. REs may undertake V-CIP to carry out:"),
              T("i) CDD for new customers"), T("ii) Conversion"),
              H("(a) V-CIP Infrastructure"), T("i) The RE should have complied")]  # fmt: skip
    assert numbers(blocks) == ["18", "18(i)", "18(ii)", "18(a)(i)"]


def test_capital_letter_subheading_inside_section() -> None:
    blocks = [H("CHAPTER X X"), H("64. Wire Transfer"),
              H("A. Information requirements"), T("i. All cross-border wire transfers"),
              H("B. Responsibilities"), T("i. Ordering RE")]  # fmt: skip
    out = assemble(blocks).paragraphs
    assert [p.para_no for p in out] == ["64(A)(i)", "64(B)(i)"]
    assert "64 Wire Transfer" in (out[0].heading_path or "")


def test_unlabelled_subheading_keeps_number_open() -> None:
    blocks = [H("CHAPTER I X"), T("7. Main text"), H("Explanation"), T("(a) clarification")]
    out = assemble(blocks).paragraphs
    assert [p.para_no for p in out] == ["7", "7(a)"]
    assert out[1].heading_path.endswith("7 > Explanation")  # type: ignore[union-attr]


def test_duplicates_are_kept_and_warned() -> None:
    out = assemble([H("Annex II"), T("1. Governor"), T("2. Chairman"), T("1. Governor again")])
    assert [p.para_no for p in out.paragraphs] == ["Annex II-1", "Annex II-2", "Annex II-1#2"]
    assert any("duplicate" in w for w in out.warnings)


def test_tables_are_named_after_their_paragraph() -> None:
    table = Block("table", rows=[["Type", "Limit"], ["Small account", "50,000"]])
    out = assemble([H("CHAPTER I X"), T("23. Small accounts"), table]).paragraphs
    assert out[1].para_no == "23/table-1" and out[1].is_table
    assert out[1].text == "Type | Limit\nSmall account | 50,000"


def test_footnotes_attach_and_missing_ones_warn() -> None:
    notes = {"F2": Footnote("F2", "3", "Amended vide circular X dated October 17, 2023")}
    out = assemble([H("CHAPTER I X"), T("2. Applicability"), T("(a) applies", "F2", "F9")],
                   notes)  # fmt: skip
    item = next(p for p in out.paragraphs if p.para_no == "2(a)")
    assert [f.marker for f in item.footnotes] == ["3"]
    assert any("F9" in w for w in out.warnings)


def test_front_matter_and_caps_headings_are_not_paragraphs() -> None:
    out = numbers([H("RBI/DBR/2015-16/18"), H("February 25, 2016"), T("INTRODUCTION"),
                   T("In order to prevent ...")])  # fmt: skip
    assert out == ["preamble-p1"]


def test_document_without_chapters_keeps_official_numbers() -> None:
    # e.g. the PPI master directions: a covering letter, then 1.1 ... 19.2 with no CHAPTER.
    blocks = [T("RBI/DPSS/2021-22/82"), H("1. Introduction"), T("1.1 In exercise of powers"),
              T("1.2 Short title"), T("(a) These Directions shall be called"), H("7. Limits"),
              T("7.2 Loading limit")]  # fmt: skip
    out = numbers(blocks)
    assert "1.1" in out and "1.2(a)" in out and "7.2" in out
    assert not any(n.startswith("preamble-") and n[9:10].isdigit() for n in out)


def test_numbers_before_a_chapter_are_still_preamble() -> None:
    out = numbers([T("2. These Directions are issued under the Act"), H("CHAPTER I X"),
                   T("2. Applicability")])  # fmt: skip
    assert out == ["preamble-2", "2"]


def test_annex_alone_does_not_turn_the_body_into_preamble() -> None:
    out = numbers([H("1. Introduction"), T("1.1 Scope"), T("7.2 Loading limit"),
                   H("Annex I"), T("1. Form of declaration")])  # fmt: skip
    assert out == ["1.1", "7.2", "Annex I-1"]
