"""Description Analysis Agent: semantic sentence embeddings."""
from functools import lru_cache
import importlib.util
import os
from threading import RLock

MODEL_ID = os.getenv("TEXT_MODEL_ID", "sentence-transformers/all-MiniLM-L6-v2")
_MODEL_LOCK = RLock()


@lru_cache(maxsize=1)
def _load():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_ID, device="cpu")


@lru_cache(maxsize=2048)
def _embedding(text: str):
    """Cache normalized pretrained text vectors for recurring report content."""
    with _MODEL_LOCK:
        model = _load()
        vector = model.encode([text], normalize_embeddings=True, convert_to_tensor=True)
        return vector[0].detach().cpu()


def analyze(description_a: str, description_b: str) -> dict:
    import torch
    with _MODEL_LOCK:
        vector_a = _embedding(description_a)
        vector_b = _embedding(description_b)
        score = float(torch.dot(vector_a, vector_b).item())
    return {"score": max(0.0, min(1.0, score)), "model": MODEL_ID}


def status() -> str:
    if importlib.util.find_spec("sentence_transformers") is None:
        return "missing dependency: install requirements.txt"
    return "ready" if _load.cache_info().currsize else "available (loads on first match)"
