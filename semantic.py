"""Local cosine search over the supplied case's current chunks."""

from functools import cache
from threading import Lock

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
# Chosen on semantic_development.json before evaluating the held-out cases.
DEFAULT_THRESHOLD = 0.35
model_lock = Lock()


class SemanticUnavailable(Exception):
    """The optional dependency or locally cached model could not load."""


@cache
def load_model():
    try:
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(min(4, torch.get_num_threads()))
        return SentenceTransformer(
            MODEL_ID, revision=MODEL_REVISION, device="cpu", local_files_only=True,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise SemanticUnavailable(
            "Install requirements-semantic.txt and cache the Caseleaf semantic model locally."
        ) from error


def semantic_rank(chunks, question, *, threshold=DEFAULT_THRESHOLD):
    if not chunks or not question.strip():
        return []
    texts = [question] + [chunk["text"] for chunk in chunks]
    with model_lock:
        vectors = load_model().encode(
            texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
        )
    scores = vectors[1:] @ vectors[0]
    best = sorted(range(len(chunks)), key=lambda index: -scores[index])[:3]
    return [dict(chunks[index], score=float(scores[index])) for index in best if scores[index] >= threshold]
