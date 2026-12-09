"""Image Analysis Agent: compare image embeddings from pretrained CLIP."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path
from threading import RLock

MODEL_ID = os.getenv("CLIP_MODEL_ID", "openai/clip-vit-base-patch32")
_MODEL_LOCK = RLock()


@lru_cache(maxsize=1)
def _load():
    import torch
    from transformers import CLIPModel, CLIPProcessor
    device = torch.device("cpu")
    processor = CLIPProcessor.from_pretrained(MODEL_ID)
    model = CLIPModel.from_pretrained(MODEL_ID).to(device).eval()
    return torch, processor, model, device


@lru_cache(maxsize=512)
def _embedding(path: str, modified_ns: int, file_size: int):
    """Reuse each normalized photo's actual CLIP embedding across report pairs."""
    from PIL import Image
    with _MODEL_LOCK:
        torch, processor, model, device = _load()
        with Image.open(path) as source:
            inputs = processor(images=[source.convert("RGB")], return_tensors="pt")
        inputs = {key: value.to(device) for key, value in inputs.items()}
        with torch.inference_mode():
            features = model.get_image_features(**inputs)
            if hasattr(features, "pooler_output"):
                features = features.pooler_output
                hidden_size = model.config.vision_config.hidden_size
                if features.shape[-1] == hidden_size:
                    features = model.visual_projection(features)
            elif hasattr(features, "image_embeds"):
                features = features.image_embeds
            features = torch.nn.functional.normalize(features, p=2, dim=-1)
        return features[0].detach().cpu()


def analyze(image_a: str, image_b: str) -> dict:
    import torch
    path_a, path_b = Path(image_a), Path(image_b)
    stat_a, stat_b = path_a.stat(), path_b.stat()
    feature_a = _embedding(str(path_a), stat_a.st_mtime_ns, stat_a.st_size)
    feature_b = _embedding(str(path_b), stat_b.st_mtime_ns, stat_b.st_size)
    similarity = torch.sum(feature_a * feature_b).item()
    return {"score": max(0.0, min(1.0, float(similarity))), "model": MODEL_ID}


def status() -> str:
    if importlib.util.find_spec("transformers") is None or importlib.util.find_spec("torch") is None:
        return "missing dependency: install requirements.txt"
    return "ready" if _load.cache_info().currsize else "available (loads on first match)"
