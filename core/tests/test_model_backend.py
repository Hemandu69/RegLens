"""MODEL_BACKEND picks ONNX (default, fits 512 MB) or PyTorch; vectors never mix."""

import pytest

from reglens_core.config import settings
from reglens_core.retrieval import models
from reglens_core.retrieval.models import (
    CrossEncoderReranker,
    OnnxEmbedder,
    OnnxReranker,
    SentenceTransformerEmbedder,
    default_embedder,
    default_reranker,
)


def test_onnx_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "model_backend", "onnx")
    monkeypatch.setattr(settings, "reranker_enabled", True)
    assert isinstance(default_embedder(), OnnxEmbedder)
    assert isinstance(default_reranker(), OnnxReranker)


def test_torch_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "model_backend", "torch")
    monkeypatch.setattr(settings, "reranker_enabled", True)
    assert isinstance(default_embedder(), SentenceTransformerEmbedder)
    assert isinstance(default_reranker(), CrossEncoderReranker)


def test_reranker_off_and_bad_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "reranker_enabled", False)
    assert default_reranker() is None
    monkeypatch.setattr(settings, "model_backend", "cuda")
    with pytest.raises(ValueError, match="onnx or torch"):
        default_embedder()


def test_onnx_version_names_the_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    # A different version string is what makes the embed job re-embed every chunk on a switch.
    monkeypatch.setattr(models, "_fastembed_version", lambda: "9.9")
    assert OnnxEmbedder("BAAI/bge-small-en-v1.5").version == (
        "BAAI/bge-small-en-v1.5@onnx-fastembed-9.9"
    )
