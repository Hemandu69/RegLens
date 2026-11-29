"""Embedding and re-ranking models behind small interfaces.

- OnnxEmbedder / OnnxReranker (default): the BGE models through ONNX Runtime, no PyTorch.
- SentenceTransformerEmbedder / CrossEncoderReranker: the same models through PyTorch
  (MODEL_BACKEND=torch, needs the `torch` extra).
- HashEmbedder: deterministic bag-of-words vectors for tests (no downloads, no torch use).

The embedding model *version* is stored with every vector (chunks.embedding_model_version).
Search only compares vectors made by the same version, and the embed job re-embeds chunks
whose version differs, so swapping models can never mix incompatible vectors.
"""

import hashlib
import math
import re
from functools import cached_property
from typing import Protocol

from reglens_core.db.models import EMBEDDING_DIM

# bge-*-v1.5 models are trained with this prefix on the *query* side only.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    @property
    def version(self) -> str: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    @property
    def version(self) -> str: ...

    def score(self, query: str, passages: list[str]) -> list[float]: ...


def _snapshot_revision(model_name: str) -> str:
    """The cached Hugging Face commit, so a silently updated model gets a new version."""
    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(model_name, local_files_only=True)
        return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1][:12]
    except Exception:  # noqa: BLE001 - not cached yet / offline
        return "unknown"


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self._version: str | None = None

    @cached_property
    def _model(self):  # type: ignore[no-untyped-def]
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(self.model_name, device="cpu")
        get_dim = getattr(model, "get_embedding_dimension", None) or (
            model.get_sentence_embedding_dimension
        )
        dim = get_dim()
        if dim != EMBEDDING_DIM:
            raise ValueError(f"{self.model_name} makes {dim}-dim vectors; schema expects "
                             f"{EMBEDDING_DIM} (needs a migration)")  # fmt: skip
        return model

    @property
    def version(self) -> str:
        if self._version is None:
            self._model  # noqa: B018 - load (and download) first so the revision exists
            self._version = f"{self.model_name}@{_snapshot_revision(self.model_name)}"
        return self._version

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(
            texts, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False
        )
        return [v.tolist() for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        prefix = BGE_QUERY_PREFIX if "bge" in self.model_name.lower() else ""
        return self.embed_documents([prefix + text])[0]


class CrossEncoderReranker:
    def __init__(self, model_name: str, max_length: int = 512) -> None:
        self.model_name = model_name
        self.max_length = max_length
        self._version: str | None = None

    @cached_property
    def _model(self):  # type: ignore[no-untyped-def]
        from sentence_transformers import CrossEncoder

        return CrossEncoder(self.model_name, device="cpu", max_length=self.max_length)

    @property
    def version(self) -> str:
        if self._version is None:
            self._model  # noqa: B018
            self._version = f"{self.model_name}@{_snapshot_revision(self.model_name)}"
        return self._version

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        # sentence-transformers already applies a sigmoid for single-label cross-encoders,
        # so these are 0..1 relevance scores. (Applying another sigmoid squashed them into
        # 0.50-0.73: caught on 28 Nov 2026 while tuning abstention.)
        scores = self._model.predict([(query, p) for p in passages], show_progress_bar=False)
        return [float(x) for x in scores]


def _fastembed_version() -> str:
    from importlib.metadata import version

    return version("fastembed")


class OnnxEmbedder:
    """The BGE model through ONNX Runtime (fastembed): no PyTorch, about half the memory.

    fastembed ships a quantized export, so its vectors differ slightly from the PyTorch
    model's. The version string says so, and the embed job re-embeds every chunk when the
    backend changes: vectors from the two are never compared with each other."""

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self.batch_size = batch_size

    @cached_property
    def _model(self):  # type: ignore[no-untyped-def]
        from fastembed import TextEmbedding

        model = TextEmbedding(self.model_name, threads=None)
        dim = len(next(iter(model.embed(["dimension check"]))))
        if dim != EMBEDDING_DIM:
            raise ValueError(f"{self.model_name} makes {dim}-dim vectors; schema expects "
                             f"{EMBEDDING_DIM} (needs a migration)")  # fmt: skip
        return model

    @property
    def version(self) -> str:
        return f"{self.model_name}@onnx-fastembed-{_fastembed_version()}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out = []
        for v in self._model.embed(texts, batch_size=self.batch_size):
            norm = math.sqrt(float((v * v).sum())) or 1.0
            out.append([float(x) / norm for x in v])
        return out

    def embed_query(self, text: str) -> list[float]:
        prefix = BGE_QUERY_PREFIX if "bge" in self.model_name.lower() else ""
        return self.embed_documents([prefix + text])[0]


class OnnxReranker:
    """bge-reranker-base through ONNX Runtime. Scores go through a sigmoid to 0..1, the
    same scale as the PyTorch cross-encoder, so ABSTAIN_MIN_RERANK_SCORE means the same."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name

    @cached_property
    def _model(self):  # type: ignore[no-untyped-def]
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(self.model_name)

    @property
    def version(self) -> str:
        return f"{self.model_name}@onnx-fastembed-{_fastembed_version()}"

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        return [1 / (1 + math.exp(-float(x))) for x in self._model.rerank(query, passages)]


_TOKEN = re.compile(r"[a-z0-9]+")


class HashEmbedder:
    """Test double: hashed bag of words, L2-normalised. Shared words => higher cosine."""

    version = "hash-bow-v1"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * EMBEDDING_DIM
        for tok in _TOKEN.findall(text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            v[h % EMBEDDING_DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class WordOverlapReranker:
    """Test double: fraction of query words present in the passage."""

    version = "overlap-v1"

    def score(self, query: str, passages: list[str]) -> list[float]:
        q = set(_TOKEN.findall(query.lower()))
        return [len(q & set(_TOKEN.findall(p.lower()))) / (len(q) or 1) for p in passages]


def _torch_backend() -> bool:
    from reglens_core.config import settings

    backend = settings.model_backend.lower().strip()
    if backend not in ("onnx", "torch"):
        raise ValueError(f"MODEL_BACKEND must be onnx or torch, not {settings.model_backend!r}")
    return backend == "torch"


def default_embedder() -> Embedder:
    from reglens_core.config import settings

    if _torch_backend():
        return SentenceTransformerEmbedder(settings.embedding_model)
    return OnnxEmbedder(settings.embedding_model)


def default_reranker() -> Reranker | None:
    from reglens_core.config import settings

    if not settings.reranker_enabled:
        return None
    if _torch_backend():
        return CrossEncoderReranker(settings.reranker_model)
    return OnnxReranker(settings.reranker_model)
