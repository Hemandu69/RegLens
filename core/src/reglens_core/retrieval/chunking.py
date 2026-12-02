"""Paragraph -> chunks.

RBI paragraphs are the natural unit, so most paragraphs become exactly one chunk. Only long
ones are split (bge-small reads at most 512 tokens), at sentence boundaries, with a small
overlap. Every chunk keeps its paragraph number and heading path, so a hit on chunk 2 of
paragraph 38.1 is still cited as "38.1".

The text that gets embedded is prefixed with the heading path and number ("Chapter VI > 38 >
38.1: ..."). Short clauses like "(ii) property tax receipt;" are meaningless alone; the prefix
tells the model what they belong to.
"""

import re
from dataclasses import dataclass

# Bump when the embedded text format changes: stored vectors are tagged with
# "<model>@<revision>|chunks-<CHUNK_FORMAT>", so a bump forces re-embedding.
# v3: the context also spells out abbreviations the direction defines ("SCN = Show Cause
# Notice"), so clauses that use only the abbreviation match questions in full words.
CHUNK_FORMAT = "v3"
PARENT_CONTEXT_CHARS = 300

MAX_WORDS = 300  # ~400 tokens of English legal text, under bge's 512-token limit
OVERLAP_WORDS = 40
TABLE_ROWS_PER_CHUNK = 15

_SENTENCE_END = re.compile(r"(?<=[.;:])\s+(?=[A-Z(\"“])")


@dataclass(frozen=True)
class ChunkText:
    index: int
    text: str


def _split_sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        parts.extend(s for s in _SENTENCE_END.split(line) if s.strip())
    return parts


def _windows(sentences: list[str], max_words: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = sentence.split()
        if len(words) > max_words:  # one giant sentence: hard-split by words
            for i in range(0, len(words), max_words - overlap):
                piece = " ".join(words[i : i + max_words])
                if current:
                    chunks.append(" ".join(current))
                    current, count = [], 0
                chunks.append(piece)
            continue
        if count + len(words) > max_words and current:
            chunks.append(" ".join(current))
            tail = " ".join(current).split()[-overlap:]
            current, count = [" ".join(tail)], len(tail)
        current.append(sentence)
        count += len(words)
    if current:
        chunks.append(" ".join(current))
    return chunks


def chunk_paragraph(
    text: str,
    is_table: bool = False,
    max_words: int = MAX_WORDS,
    overlap: int = OVERLAP_WORDS,
) -> list[ChunkText]:
    if is_table:
        rows = [r for r in text.splitlines() if r.strip()]
        header, body = (rows[0], rows[1:]) if len(rows) > 1 else ("", rows)
        groups = [
            body[i : i + TABLE_ROWS_PER_CHUNK] for i in range(0, len(body), TABLE_ROWS_PER_CHUNK)
        ]
        pieces = ["\n".join([header, *g]).strip() for g in groups] or [text]
    elif len(text.split()) <= max_words:
        pieces = [text]
    else:
        pieces = _windows(_split_sentences(text), max_words, overlap)
    return [ChunkText(i, p) for i, p in enumerate(pieces)]


def chunk_heading(heading_path: str | None, para_no: str) -> str:
    return f"{heading_path} > {para_no}" if heading_path else para_no


def parent_para_no(para_no: str) -> str | None:
    """3(a)(xiv)(b) -> 3(a)(xiv); 5.2.1 -> 5.2; Annex I-2(a) -> Annex I-2; 38 -> None."""
    base = para_no.split("#", 1)[0]
    if base.endswith(")") and "(" in base:
        parent = base[: base.rindex("(")]
        return parent or None
    head, _, tail = base.rpartition("-")
    number = tail if head else base
    if "." in number:
        parent_num = number.rsplit(".", 1)[0]
        return f"{head}-{parent_num}" if head else parent_num
    return None


def parent_context(parent_text: str | None) -> str | None:
    if not parent_text:
        return None
    text = " ".join(parent_text.split())
    return text if len(text) <= PARENT_CONTEXT_CHARS else text[:PARENT_CONTEXT_CHARS] + " ..."


def embedding_input(heading: str, text: str, context: str | None = None) -> str:
    parts = [heading, context, text] if context else [heading, text]
    return "\n".join(parts)


def index_version(embedder_version: str) -> str:
    return f"{embedder_version}|chunks-{CHUNK_FORMAT}"
