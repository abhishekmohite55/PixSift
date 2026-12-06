"""Stage 4: CLIP ViT-B/32 (open_clip). Turns images and text into 512-number vectors that
point the same way when they show the same thing.

torch and open_clip are imported only here, on first use, so the app starts as fast as before.
Vectors are unit length, so the dot product of two vectors is their cosine similarity.
"""
import threading
from functools import cache

from pixsift import config

_load_lock = threading.Lock()  # the embed thread and the Search page may ask at the same time


def pick_device() -> str:
    import torch

    if config.CLIP_DEVICE != "auto":
        return config.CLIP_DEVICE
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_model():
    """(model, preprocess, tokenizer, device), loaded once per process. The first call
    downloads the weights (about 600 MB) into the Hugging Face cache."""
    with _load_lock:
        return _load()


@cache
def _load():
    import open_clip

    device = pick_device()
    model, _, preprocess = open_clip.create_model_and_transforms(
        config.CLIP_MODEL, pretrained=config.CLIP_PRETRAINED, device=device)
    model.eval()
    if device == "cuda":
        model.half()  # half precision: about twice as fast, half the GPU memory (4 GB card)
    return model, preprocess, open_clip.get_tokenizer(config.CLIP_MODEL), device


def _unit(vectors) -> list[list[float]]:
    vectors = vectors.float()
    return (vectors / vectors.norm(dim=-1, keepdim=True)).cpu().tolist()


def image_vectors(tensors: list) -> list[list[float]]:
    """Vectors for a batch of preprocessed images (tensors from load_model()[1])."""
    import torch

    model, _, _, device = load_model()
    batch = torch.stack(tensors).to(device)
    if device == "cuda":
        batch = batch.half()
    with torch.no_grad():
        return _unit(model.encode_image(batch))


def text_vector(text: str) -> list[float]:
    """Vector for a search text such as "sunset at the beach"."""
    import torch

    model, _, tokenizer, device = load_model()
    with torch.no_grad():
        return _unit(model.encode_text(tokenizer([text]).to(device)))[0]
