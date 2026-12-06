import os
import threading
from pathlib import Path

MODEL_NAME = "jinaai/jina-embeddings-v2-base-code"

CACHE_DIR = Path(
    os.getenv("FASTEMBED_CACHE_PATH", Path.home() / ".cache" / "devpilot-models" / "fastembed")
)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Memory use of the attention layers grows with batch_size x (sequence length)^2,
# so both are capped. Raise them only if you have plenty of RAM.
BATCH_SIZE = max(1, int(os.getenv("EMBED_BATCH_SIZE", "8")))     # texts per model call
MAX_CHARS = max(200, int(os.getenv("EMBED_MAX_CHARS", "2000")))  # about 500-700 tokens of code
SLICE_SIZE = 32                                                  # texts per progress step

_model = None
_model_lock = threading.Lock()


def _get_model():
    """Load the embedding model on first use, once, even under concurrent calls."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from fastembed import TextEmbedding

                _model = TextEmbedding(model_name=MODEL_NAME, cache_dir=str(CACHE_DIR))
    return _model


def _prepare(text: str) -> str:
    """Trim the text sent to the model. The stored chunk text is not changed."""
    return text.strip()[:MAX_CHARS]


def generate_embedding(text: str) -> list[float]:
    """
    Generate an embedding for a single text, code chunk or search query.
    """

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    vector = next(iter(_get_model().embed([_prepare(text)], batch_size=1)))
    return vector.tolist()


def generate_embeddings(texts: list[str], on_progress=None) -> list[list[float]]:
    """
    Generate embeddings for many chunks with bounded memory.

    Texts are processed shortest first, so a batch is never padded up to one
    very long chunk, and in small slices of at most BATCH_SIZE per model call.
    The result is returned in the original order.

    on_progress(done, total) is called after every slice when given.
    """

    if not texts:
        return []

    if any(not text or not text.strip() for text in texts):
        raise ValueError("Texts cannot contain empty values.")

    prepared = [_prepare(text) for text in texts]
    order = sorted(range(len(prepared)), key=lambda i: len(prepared[i]))
    results: list[list[float] | None] = [None] * len(prepared)
    model = _get_model()
    total = len(prepared)
    done = 0

    for start in range(0, total, SLICE_SIZE):
        indexes = order[start:start + SLICE_SIZE]
        vectors = model.embed([prepared[i] for i in indexes], batch_size=BATCH_SIZE)
        for i, vector in zip(indexes, vectors):
            results[i] = vector.tolist()
        done += len(indexes)

        if on_progress:
            on_progress(done, total)
        elif total > SLICE_SIZE and (done % (SLICE_SIZE * 10) == 0 or done == total):
            print(f"[EMBED] {done}/{total} chunks")

    if any(vector is None for vector in results):
        raise RuntimeError("The embedding model returned fewer vectors than texts.")

    return results  # type: ignore[return-value]