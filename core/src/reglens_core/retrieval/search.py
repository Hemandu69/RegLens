"""Hybrid retrieval: filters -> pgvector + full-text -> Reciprocal Rank Fusion -> re-rank.

Why each step (the interview version):

1. Filter first. A paragraph only counts if it was in force on the as-of date
   (effective_from <= as_of < effective_to), its document isn't withdrawn, and it matches the
   topic / business type. Superseded text is never a candidate (hard rule 2). Amending
   circulars already folded into a consolidated direction aren't searched (see _filtered).
2. Two searches, because they fail differently:
   - Vectors (bge-small, cosine) match meaning: "cooling-off period" ~ "look-up period".
   - Full-text (Postgres tsvector) matches exact terms embeddings blur: "V-CIP", "FLDG",
     "Form No. 60", reference numbers. Query words are OR-ed, so long questions still match;
     ts_rank_cd rewards paragraphs with more of them, close together.
3. Reciprocal Rank Fusion: score = sum over lists of 1 / (k + rank), k = 60. It uses ranks,
   not raw scores, so a cosine distance and a ts_rank never need to be on the same scale.
   Something ranked well by both beats something ranked first by only one.
4. Re-rank: a cross-encoder reads (question, passage) together, which is far more accurate
   than comparing two separately computed vectors, but too slow to run on everything. So it
   only re-orders the top ~30 fused candidates; we keep the best 5-8. Its top score also
   drives abstention in step 6.

pgvector detail: with filters in the WHERE clause, a plain HNSW scan can return fewer than
LIMIT rows (it finds the nearest vectors first, then filters drop them). pgvector 0.8's
`hnsw.iterative_scan` keeps scanning until enough filtered rows are found.
"""

import re
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import Select, and_, func, literal_column, or_, select, text
from sqlalchemy.orm import Session, aliased

from reglens_core.db.models import Amendment, Chunk, Document, Paragraph
from reglens_core.db.vocab import DocumentType
from reglens_core.retrieval.chunking import index_version
from reglens_core.retrieval.models import Embedder, Reranker

RRF_K = 60
# Full text's share in the merge. Equal weights (1.0) were best with one direction indexed;
# with four (KYC, digital lending, payment aggregators, PPIs) shared words like "account",
# "limit" and "KYC" made keyword ranks noisy, and 0.3 scored best on the dev split
# (hybrid Recall@5 78.8% -> 86.5%, 29 Nov 2026). Full text still decides ties and finds exact
# terms such as "V-CIP" that the vectors miss. Tuned on dev only.
FTS_WEIGHT = 0.3
CANDIDATES_PER_LIST = 50
RERANK_POOL = 30
CONSOLIDATED = (DocumentType.MASTER_DIRECTION.value, DocumentType.MASTER_CIRCULAR.value)
Target = aliased(Document)


@dataclass(frozen=True)
class Filters:
    as_of: date = field(default_factory=date.today)
    topics: tuple[str, ...] = ()
    business_type: str | None = None


@dataclass
class Hit:
    chunk_id: int
    paragraph_id: int
    document_id: int
    para_no: str
    heading_path: str | None
    text: str
    document_title: str
    document_url: str
    ref_no: str | None
    effective_from: date
    effective_to: date | None
    has_newer_version: bool  # in force on as_of, but replaced since (show a warning)
    applies_to_confirmed: bool
    vector_rank: int | None = None
    fts_rank: int | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None
    vector_similarity: float | None = None  # cosine similarity, 1 = identical


@dataclass
class SearchResult:
    hits: list[Hit]
    mode: str
    timings_ms: dict[str, float]
    embedding_model: str | None
    reranker_model: str | None
    # Best cosine similarity of any chunk to the query (after filters). Unlike RRF scores it
    # is comparable across questions, so it can drive abstention.
    top_similarity: float | None = None


def _filtered(q: Select, f: Filters) -> Select:  # type: ignore[type-arg]
    q = q.join(Paragraph, Paragraph.id == Chunk.paragraph_id).join(
        Document, Document.id == Paragraph.document_id
    )
    conds = [
        Paragraph.effective_from <= f.as_of,
        or_(Paragraph.effective_to.is_(None), Paragraph.effective_to > f.as_of),
        or_(Document.withdrawn_on.is_(None), Document.withdrawn_on > f.as_of),
        # An amending circular whose changes are linked into a consolidated direction is
        # not searched: the direction's own versioned paragraphs carry those changes (with
        # dates), and the circular's "in paragraph 38, the following shall be substituted"
        # wording only crowds them out. It stays in the source viewer and version history.
        ~select(Amendment.id)
        .join(Target, Target.id == Amendment.target_document_id)
        .where(
            Amendment.source_document_id == Document.id,
            Amendment.status != "rejected",
            Target.doc_type.in_(CONSOLIDATED),
        )
        .exists(),
    ]
    if f.topics:
        conds.append(Document.topics.overlap(list(f.topics)))
    if f.business_type:
        # Empty applies_to means "not classified yet": keep it rather than silently hide it.
        conds.append(
            or_(
                Document.applies_to.contains([f.business_type]),
                func.cardinality(Document.applies_to) == 0,
            )
        )
    return q.where(and_(*conds))


def same_model(index_version: str):  # type: ignore[no-untyped-def]
    """Chunks embedded by the same model, whatever the chunk format ("<model>|chunks-v3"
    also accepts "|chunks-v2"). The vectors are comparable; only the extra context differs.
    So a format change never leaves production without semantic search while the daily
    job rebuilds the chunks in the new format."""
    model = index_version.split("|chunks-", 1)[0]
    return Chunk.embedding_model_version.startswith(f"{model}|chunks-", autoescape=True)


def vector_search(
    s: Session, query_vec: list[float], model_version: str, f: Filters, k: int
) -> list[tuple[int, float]]:
    """(chunk id, cosine similarity), best first."""
    s.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    distance = Chunk.embedding.cosine_distance(query_vec)
    inner = (
        _filtered(select(Chunk.id, distance.label("d")), f)
        .where(Chunk.embedding.is_not(None), same_model(model_version))
        .order_by(distance)
        .limit(k)
        .cte("v")
        .prefix_with("MATERIALIZED")
    )
    # relaxed_order may return rows slightly out of order: re-sort the materialised result.
    rows = s.execute(select(inner.c.id, inner.c.d).order_by(inner.c.d)).all()
    return [(cid, 1.0 - float(d)) for cid, d in rows]


# BM25-style lexical scoring on top of Postgres full-text search.
#
# Postgres ts_rank has no IDF: it can't tell that "customer" is in most paragraphs while
# "CKYCR" is in a handful, so long paragraphs full of common words win (measured: 22.5%
# Recall@5 with ts_rank_cd). Here each query lexeme gets a BM25 IDF from the chunk_lexemes
# view (document frequency via ts_stat), and each matching chunk scores
#     sum over matched lexemes of  idf * (k1 + 1) / (1 + k1 * (1 - b + b * len / avg_len))
# i.e. BM25 with term frequency taken as 1. Lexemes in more than MAX_DF of chunks are
# dropped (near-zero IDF, and they'd make the GIN lookups slow).
BM25_K1 = 1.2
BM25_B = 0.75
MAX_DF = 0.5
_LEXICAL_POOL = 400  # unfiltered candidates; filters are applied afterwards

_BM25_SQL = text(
    """
    WITH stats AS (
        SELECT count(*)::float AS n, avg(length(tsv))::float AS avg_len FROM chunks
    ),
    q AS (
        SELECT DISTINCT l.word,
               ln((stats.n - s.ndoc + 0.5) / (s.ndoc + 0.5) + 1) AS idf
        FROM unnest(tsvector_to_array(to_tsvector('english', :query))) AS l(word)
        JOIN chunk_lexemes s ON s.word = l.word
        CROSS JOIN stats
        WHERE s.ndoc <= stats.n * :max_df
    )
    SELECT c.id,
           sum(q.idf * (:k1 + 1)
               / (1 + :k1 * (1 - :b + :b * length(c.tsv) / NULLIF(stats.avg_len, 0))))
             AS score
    FROM q
    JOIN chunks c ON c.tsv @@ to_tsquery('simple', quote_literal(q.word))
    CROSS JOIN stats
    GROUP BY c.id
    ORDER BY score DESC, c.id
    LIMIT :pool
    """
)


def fulltext_search(s: Session, query: str, f: Filters, k: int) -> list[int]:
    ranked = [
        row[0]
        for row in s.execute(
            _BM25_SQL,
            {"query": query, "max_df": MAX_DF, "k1": BM25_K1, "b": BM25_B, "pool": _LEXICAL_POOL},
        )
    ]
    if not ranked:
        return []
    allowed = set(s.scalars(_filtered(select(Chunk.id), f).where(Chunk.id.in_(ranked))).all())
    return [cid for cid in ranked if cid in allowed][:k]


def rrf(
    ranked_lists: list[list[int]], k: int = RRF_K, weights: list[float] | None = None
) -> dict[int, float]:
    scores: dict[int, float] = {}
    for i, ranked in enumerate(ranked_lists):
        weight = weights[i] if weights else 1.0
        for rank, item in enumerate(ranked, start=1):
            scores[item] = scores.get(item, 0.0) + weight / (k + rank)
    return scores


def _load_hits(s: Session, chunk_ids: list[int]) -> dict[int, Hit]:
    if not chunk_ids:
        return {}
    newer = (
        select(func.count())
        .select_from(Paragraph.__table__.alias("p2"))
        .where(
            literal_column("p2.document_id") == Paragraph.document_id,
            literal_column("p2.para_no") == Paragraph.para_no,
            literal_column("p2.effective_from") > Paragraph.effective_from,
        )
        .scalar_subquery()
    )
    rows = s.execute(
        select(
            Chunk.id,
            Chunk.text,
            Paragraph.id,
            Paragraph.document_id,
            Paragraph.para_no,
            Paragraph.heading_path,
            Paragraph.effective_from,
            # A repealed direction ends every paragraph in it, whatever the paragraph says.
            func.coalesce(Paragraph.effective_to, Document.withdrawn_on),
            Document.title,
            Document.url,
            Document.ref_no,
            Document.applies_to_confirmed,
            (newer > 0).label("has_newer"),
        )  # fmt: skip
        .join(Paragraph, Paragraph.id == Chunk.paragraph_id)
        .join(Document, Document.id == Paragraph.document_id)
        .where(Chunk.id.in_(chunk_ids))
    ).all()
    return {
        r[0]: Hit(
            chunk_id=r[0],
            text=r[1],
            paragraph_id=r[2],
            document_id=r[3],
            para_no=r[4],
            heading_path=r[5],
            effective_from=r[6],
            effective_to=r[7],
            document_title=r[8],
            document_url=r[9],
            ref_no=r[10],
            applies_to_confirmed=r[11],
            has_newer_version=r[12],
        )  # fmt: skip
        for r in rows
    }


def retrieve(
    s: Session,
    query: str,
    embedder: Embedder | None,
    reranker: Reranker | None = None,
    filters: Filters | None = None,
    top_k: int = 8,
    mode: str = "hybrid",
) -> SearchResult:
    """mode: "vector" | "fts" | "hybrid". The reranker (if given) runs after any mode."""
    f = filters or Filters()
    timings: dict[str, float] = {}

    def timed(name: str, fn):  # type: ignore[no-untyped-def]
        t0 = time.perf_counter()
        out = fn()
        timings[name] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    vec_ids: list[int] = []
    similarity: dict[int, float] = {}
    fts_ids: list[int] = []
    if mode in ("vector", "hybrid"):
        if embedder is None:
            raise ValueError("vector/hybrid search needs an embedder")
        qvec = timed("embed_query", lambda: embedder.embed_query(query))
        version = index_version(embedder.version)
        vec = timed("vector", lambda: vector_search(s, qvec, version, f, CANDIDATES_PER_LIST))
        vec_ids = [cid for cid, _ in vec]
        similarity = dict(vec)
    if mode in ("fts", "hybrid"):
        fts_ids = timed("fulltext", lambda: fulltext_search(s, query, f, CANDIDATES_PER_LIST))

    lists = [(ids, w) for ids, w in ((vec_ids, 1.0), (fts_ids, FTS_WEIGHT)) if ids]
    fused = rrf([ids for ids, _ in lists], weights=[w for _, w in lists])
    order = sorted(fused, key=lambda cid: -fused[cid])
    # A few spare candidates so dropping duplicate wordings doesn't shorten the list.
    pool = order[: RERANK_POOL if reranker else top_k + 4]
    hits_by_id = _load_hits(s, pool)
    hits = [hits_by_id[cid] for cid in pool if cid in hits_by_id]
    vrank = {cid: i for i, cid in enumerate(vec_ids, start=1)}
    frank = {cid: i for i, cid in enumerate(fts_ids, start=1)}
    for h in hits:
        h.vector_rank, h.fts_rank, h.rrf_score = (
            vrank.get(h.chunk_id),
            frank.get(h.chunk_id),
            fused[h.chunk_id],
        )
        h.vector_similarity = similarity.get(h.chunk_id)

    if reranker and hits:
        passages = ["\n".join([f"{h.heading_path or ''} > {h.para_no}", h.text]) for h in hits]
        scores = timed("rerank", lambda: reranker.score(query, passages))
        for h, sc in zip(hits, scores, strict=True):
            h.rerank_score = sc
        hits.sort(key=lambda h: -(h.rerank_score or 0.0))

    return SearchResult(
        hits=_dedupe_paragraphs(hits)[:top_k],
        mode=mode + ("+rerank" if reranker else ""),
        timings_ms=timings,
        embedding_model=embedder.version if embedder and mode != "fts" else None,
        reranker_model=reranker.version if reranker else None,
        top_similarity=max(similarity.values()) if similarity else None,
    )


def _dedupe_paragraphs(hits: list[Hit]) -> list[Hit]:
    """One citation per paragraph, and one per wording.

    Two chunks of one long paragraph are one citation: keep the better-ranked chunk. RBI's
    entity-wise directions (the KYC directions for commercial banks and for NBFCs, say)
    repeat many paragraphs word for word; when a question isn't narrowed to one kind of
    business, the same wording twice would crowd out everything else, so keep the
    better-ranked copy. Short texts (headings, "Deleted") are never merged.
    """
    seen: set[int] = set()
    wordings: set[str] = set()
    out = []
    for h in hits:
        wording = _WORDS.sub("", h.text.lower())
        if h.paragraph_id in seen or (len(wording) >= 60 and wording in wordings):
            continue
        seen.add(h.paragraph_id)
        wordings.add(wording)
        out.append(h)
    return out


_WORDS = re.compile(r"[^a-z0-9]+")


def with_siblings(
    s: Session,
    hits: list[Hit],
    as_of: date,
    version: str,
    top: int = 3,
    per_hit: int = 2,
    cap: int = 4,
) -> list[Hit]:
    """Extra sources for answering: the clauses next to a retrieved list item.

    RBI puts a rule's numbers in its sub-clauses: 6(1) says "issue a show cause notice",
    6(2) says "give not less than 21 days to reply". A question can match 6(1) and miss
    6(2); the model can only cite what it is shown. So for the top hits, add up to
    `per_hit` siblings (or, for a parent, its first sub-clauses), nearest by position, in
    force on the same date. Search results and the retrieval metrics are unchanged.
    """
    from reglens_core.retrieval.chunking import parent_para_no

    have = {h.paragraph_id for h in hits}
    wanted: list[int] = []
    for h in hits[:top]:
        group = parent_para_no(h.para_no) or h.para_no.split("#", 1)[0]
        child = re.compile(rf"^{re.escape(group)}\([^()]+\)$")
        rows = s.execute(
            select(Paragraph.id, Paragraph.para_no, Paragraph.position).where(
                Paragraph.document_id == h.document_id,
                Paragraph.para_no.startswith(f"{group}("),
                Paragraph.effective_from <= as_of,
                or_(Paragraph.effective_to.is_(None), Paragraph.effective_to > as_of),
            )
        ).all()
        here = next((r.position for r in rows if r.id == h.paragraph_id), None)
        near = sorted(
            (r for r in rows if child.match(r.para_no) and r.id not in have),
            key=lambda r: abs(r.position - here) if here is not None else r.position,
        )
        for r in near[:per_hit]:
            if r.id not in have and len(wanted) < cap:
                have.add(r.id)
                wanted.append(r.id)
    if not wanted:
        return []
    first_chunk = {
        pid: cid
        for pid, cid in s.execute(
            select(Chunk.paragraph_id, func.min(Chunk.id))
            .where(Chunk.paragraph_id.in_(wanted), same_model(version))
            .group_by(Chunk.paragraph_id)
        ).all()
    }
    loaded = _load_hits(s, [first_chunk[p] for p in wanted if p in first_chunk])
    return [loaded[first_chunk[p]] for p in wanted if p in first_chunk and first_chunk[p] in loaded]
