import pytest

from reglens_core.retrieval.chunking import (
    CHUNK_FORMAT,
    MAX_WORDS,
    chunk_heading,
    chunk_paragraph,
    embedding_input,
    index_version,
    parent_context,
    parent_para_no,
)


def test_short_paragraph_is_one_chunk() -> None:
    chunks = chunk_paragraph("REs shall preserve records for five years.")
    assert [c.text for c in chunks] == ["REs shall preserve records for five years."]


def test_long_paragraph_splits_on_sentences_with_overlap() -> None:
    sentence = "The regulated entity shall verify the identity of the customer. "
    text = sentence * 60  # ~600 words
    chunks = chunk_paragraph(text)
    assert len(chunks) >= 2
    assert all(len(c.text.split()) <= MAX_WORDS + 15 for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    # overlap: the second chunk starts with words from the end of the first
    assert chunks[1].text.split()[:5] == chunks[0].text.split()[-40:][:5]


def test_one_giant_sentence_is_hard_split() -> None:
    chunks = chunk_paragraph("word " * 700)
    assert len(chunks) >= 3


def test_tables_split_by_rows_and_repeat_the_header() -> None:
    rows = ["Type | Limit"] + [f"Account {i} | {i}00" for i in range(40)]
    chunks = chunk_paragraph("\n".join(rows), is_table=True)
    assert len(chunks) == 3
    assert all(c.text.startswith("Type | Limit") for c in chunks)


@pytest.mark.parametrize(
    ("para_no", "parent"),
    [
        ("3(a)(xiv)(b)", "3(a)(xiv)"),
        ("23(iii)", "23"),
        ("5.2.1", "5.2"),
        ("Annex I-2(a)", "Annex I-2"),
        ("Annex I-2.1", "Annex I-2"),
        ("3(a)#2", "3"),
        ("38", None),
        ("preamble-p1", None),
    ],
)
def test_parent_para_no(para_no: str, parent: str | None) -> None:
    assert parent_para_no(para_no) == parent


def test_embedding_input_includes_heading_and_parent_context() -> None:
    heading = chunk_heading("Chapter VI > 23", "23(iii)")
    ctx = parent_context("banks shall open a 'Small Account', which entails the following:")
    text = embedding_input(heading, "the balance does not exceed rupees fifty thousand.", ctx)
    assert text.splitlines() == [
        "Chapter VI > 23 > 23(iii)",
        "banks shall open a 'Small Account', which entails the following:",
        "the balance does not exceed rupees fifty thousand.",
    ]
    assert parent_context("x " * 500).endswith(" ...")  # type: ignore[union-attr]


def test_index_version_tags_the_chunk_format() -> None:
    assert index_version("BAAI/bge-small-en-v1.5@abc") == (
        f"BAAI/bge-small-en-v1.5@abc|chunks-{CHUNK_FORMAT}"
    )
