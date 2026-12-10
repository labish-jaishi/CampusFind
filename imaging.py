"""Visual matching and photo description.

Three backends, chosen by the IMAGE_BACKEND setting (environment variable or app config):

  clip   CLIP ViT-B/32 image embeddings through the `fastembed` package (ONNX, no PyTorch). Real AI similarity.
         Needs `pip install fastembed` and a one-time ~350 MB model download (python download_models.py).
  basic  No AI model. Compares colour histograms and a coarse colour layout with Pillow + NumPy. It is a real,
         deterministic similarity measure, but it only sees colour and layout, so the app labels it "basic" everywhere.
  off    Image similarity is not calculated; matching uses text and the other fields only.

auto (default) = clip when it can be loaded, otherwise basic. The active backend is always shown to the user and
the matcher never claims AI image matching when CLIP is not running. Similarity only SUGGESTS matches.
"""
import io
import logging
import os
import threading
import time

import numpy as np
from PIL import Image

log = logging.getLogger("campusfind.imaging")

CLIP_IMAGE_MODEL = "Qdrant/clip-ViT-B-32-vision"
CLIP_TEXT_MODEL = "Qdrant/clip-ViT-B-32-text"
MODEL_NAMES = {"clip": "clip-vit-b32", "basic": "basic-colour-v1"}
LABELS = {"clip": "AI image matching (CLIP ViT-B/32)", "basic": "Basic colour and layout comparison (CLIP model not available)", "off": "Image matching off"}
# Raw cosine -> 0..1 score. Calibrated by hand for each model (CLIP photos of similar objects score about 0.8-0.95, unrelated ones 0.4-0.6).
# Re-tune on your own data if you have time: evaluation/evaluate.py shows how the text matcher was evaluated.
CALIBRATION = {"clip": (0.55, 0.95), "basic": (0.40, 1.00)}

MODEL_DIR = os.environ.get("CAMPUSFIND_MODEL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "models")
RETRY_SECONDS = 60          # a model downloaded while the server runs is picked up within a minute

_lock = threading.Lock()
_clip = {"obj": None, "error": None, "tried_at": 0.0}


# ------------------------------------------------------------------ backend selection
class ClipBackend:
    """Thin wrapper around fastembed so the rest of the code (and the tests) only see embed_image / embed_texts."""

    def __init__(self, allow_download=False):
        """Web requests never download anything (allow_download=False): the model must already be in MODEL_DIR.
        `python download_models.py` is the one place that downloads it."""
        from fastembed import ImageEmbedding, TextEmbedding     # imported here: fastembed is optional
        if not allow_download:
            try:
                from loguru import logger
                logger.disable("fastembed")                     # a missing model is reported by CampusFind itself, not as a scary error log
            except ImportError:
                pass
        self._opts = {"cache_dir": MODEL_DIR, "local_files_only": not allow_download}
        self._img = ImageEmbedding(CLIP_IMAGE_MODEL, **self._opts)
        self._txt_cls, self._txt = TextEmbedding, None

    def embed_image(self, path):
        return np.asarray(list(self._img.embed([path]))[0], dtype=np.float32)

    def embed_texts(self, texts):
        if self._txt is None:
            self._txt = self._txt_cls(CLIP_TEXT_MODEL, **self._opts)
        return np.asarray(list(self._txt.embed(list(texts))), dtype=np.float32)


def load_clip():
    """Load CLIP from the local model folder (never from the network). Returns the backend or None; the reason is kept for the status panel.
    A failed attempt is repeated at most once a minute, and it fails fast, so no page ever waits for a download."""
    with _lock:
        if _clip["obj"] is not None:
            return _clip["obj"]
        if time.time() - _clip["tried_at"] < RETRY_SECONDS:
            return None
        _clip["tried_at"] = time.time()
        try:
            _clip["obj"] = ClipBackend()
            _clip["error"] = None
        except ImportError:
            _clip["error"] = "the 'fastembed' package is not installed (pip install fastembed)"
        except Exception:
            _clip["error"] = "the CLIP model has not been downloaded yet (run: python download_models.py)"
        if _clip["obj"] is None:
            log.info("CLIP unavailable: %s; using basic image comparison", _clip["error"])
        return _clip["obj"]


def reset():
    """Forget a failed/successful CLIP load (used by tests and the admin 'retry' action)."""
    with _lock:
        _clip.update(obj=None, error=None, tried_at=0.0)


def configured():
    return (os.environ.get("IMAGE_BACKEND") or "auto").strip().lower()


def active_backend(config=None):
    """'clip' | 'basic' | 'off' for this process."""
    if config is None:
        try:
            from flask import current_app, has_app_context
            config = current_app.config if has_app_context() else {}
        except ImportError:
            config = {}
    want = (config.get("IMAGE_BACKEND") or configured()).strip().lower()
    if want == "off":
        return "off"
    if want in ("auto", "clip"):
        if load_clip() is not None:
            return "clip"
        if want == "clip":
            return "off"          # clip was demanded explicitly: do not silently pretend with another method
    return "basic"


def status_info(config=None):
    backend = active_backend(config)
    return {"backend": backend, "label": LABELS[backend], "model": MODEL_NAMES.get(backend),
            "is_ai": backend == "clip", "error": _clip["error"] if backend != "clip" else None}


# ------------------------------------------------------------------ embeddings
def _open(path_or_bytes):
    img = Image.open(io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes)
    img.load()
    return img.convert("RGB")


def basic_vector(path):
    """Descriptor of the OBJECT in the photo (the plain background is removed first):
    square-root colour histogram over named colours (so cosine = histogram overlap) + the object's shape as a 6x6 occupancy grid. L2-normalised."""
    img = _open(path).resize((96, 96))
    arr = np.asarray(img, dtype=np.float32)
    mask = _foreground_mask(arr)
    names = _classify_array(np.asarray(img.convert("HSV")))
    hist = np.bincount(names[mask], minlength=len(COLOUR_NAMES)).astype(np.float32)
    hs = np.sqrt(hist / max(hist.sum(), 1.0))
    ys, xs = np.where(mask)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    crop = Image.fromarray((mask[y0:y1 + 1, x0:x1 + 1] * 255).astype(np.uint8)).resize((6, 6), Image.BILINEAR)
    aspect = (x1 - x0 + 1) / (y1 - y0 + 1)
    layout = np.concatenate([np.asarray(crop, dtype=np.float32).ravel() / 255.0, [2.0 * aspect / (1.0 + aspect)]])
    layout /= np.linalg.norm(layout) or 1.0
    vec = np.concatenate([hs, 0.9 * layout])
    return (vec / (np.linalg.norm(vec) or 1.0)).astype(np.float32)


def embed(path, backend):
    """(vector, model name) for an image file, or None when the file cannot be read or the backend is off."""
    try:
        if backend == "clip":
            clip = load_clip()
            if clip is None:
                return None
            v = np.asarray(clip.embed_image(path), dtype=np.float32)
            return v / (np.linalg.norm(v) or 1.0), MODEL_NAMES["clip"]
        if backend == "basic":
            return basic_vector(path), MODEL_NAMES["basic"]
    except Exception as exc:
        log.info("could not embed %s: %s", path, exc)
    return None


def to_blob(vec):
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob):
    return np.frombuffer(blob, dtype=np.float32)


def to_score(cosine, backend):
    lo, hi = CALIBRATION[backend]
    return float(min(1.0, max(0.0, (cosine - lo) / (hi - lo))))


# ------------------------------------------------------------------ stored embeddings and pair scoring
def ensure_embeddings(conn, kind, item_id, upload_folder, backend):
    """Embed every photo of a report that has no embedding for the active model yet (also upgrades old rows)."""
    if backend == "off":
        return
    model = MODEL_NAMES[backend]
    rows = conn.execute("SELECT id, filename FROM item_images WHERE kind = ? AND item_id = ? AND (embedding IS NULL OR embed_model != ?)", (kind, item_id, model)).fetchall()
    for r in rows:
        got = embed(os.path.join(upload_folder, r["filename"]), backend)
        if got:
            conn.execute("UPDATE item_images SET embedding = ?, embed_model = ? WHERE id = ?", (to_blob(got[0]), got[1], r["id"]))


def pair_score(conn, lost_id, found_id, backend):
    """Best visual similarity between any photo of the lost report and any photo of the found report.
    Returns (score 0..1, raw cosine, model) or None when either side has no usable photo."""
    if backend == "off":
        return None
    model = MODEL_NAMES[backend]
    lost = [from_blob(r["embedding"]) for r in conn.execute("SELECT embedding FROM item_images WHERE kind = 'lost' AND item_id = ? AND embed_model = ? AND embedding IS NOT NULL", (lost_id, model))]
    found = [from_blob(r["embedding"]) for r in conn.execute("SELECT embedding FROM item_images WHERE kind = 'found' AND item_id = ? AND embed_model = ? AND embedding IS NOT NULL", (found_id, model))]
    if not lost or not found:
        return None
    best = max(float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0)) for a in lost for b in found)
    return to_score(best, backend), best, model


# ------------------------------------------------------------------ photo description
COLOUR_NAMES = ["black", "white", "grey", "silver", "red", "orange", "yellow", "green", "blue", "purple", "pink", "brown", "beige"]
_IDX = {n: i for i, n in enumerate(COLOUR_NAMES)}


def _classify_array(hsv):
    """HSV array (..., 3) as produced by Pillow (0-255 each) -> index into COLOUR_NAMES for every pixel."""
    h, s, v = (hsv[..., k].astype(np.int32) for k in range(3))
    out = np.full(h.shape, _IDX["red"], dtype=np.int32)
    for name, lo, hi in (("orange", 12, 28), ("yellow", 28, 48), ("green", 48, 130), ("blue", 130, 185), ("purple", 185, 215), ("pink", 215, 245)):
        out[(h >= lo) & (h < hi)] = _IDX[name]
    out[(out == _IDX["orange"]) & (s < 110)] = _IDX["beige"]
    out[((out == _IDX["orange"]) | (out == _IDX["yellow"]) | (out == _IDX["beige"])) & (v < 150)] = _IDX["brown"]
    out[(out == _IDX["red"]) & (s < 100) & (v > 170)] = _IDX["pink"]
    low = s < 35
    out[low] = _IDX["grey"]
    out[low & (v > 150)] = _IDX["silver"]
    out[low & (v > 205)] = _IDX["white"]
    out[v < 55] = _IDX["black"]
    return out


def _foreground_mask(arr):
    """Pixels that differ from the background colour (median of the photo's border). Falls back to the whole photo."""
    ring = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    bg = np.median(ring, axis=0)
    mask = np.sqrt(((arr - bg) ** 2).sum(axis=-1)) > 45
    return mask if 0.02 < mask.mean() < 0.97 else np.ones(mask.shape, dtype=bool)


def dominant_colour(path_or_bytes):
    """Most common colour of the item (a plain background is ignored). Returns a lower-case name."""
    img = _open(path_or_bytes).resize((96, 96))
    mask = _foreground_mask(np.asarray(img, dtype=np.float32))
    names = _classify_array(np.asarray(img.convert("HSV")))[mask]
    return COLOUR_NAMES[int(np.bincount(names, minlength=len(COLOUR_NAMES)).argmax())]


# (CLIP prompt, phrase used in the description, category). The list is deliberately generic: no brands, no serial numbers.
OBJECTS = [
    ("a leather wallet", "leather wallet", "Wallets"), ("a fabric wallet", "wallet", "Wallets"), ("a card holder", "card holder", "Wallets"),
    ("a wristwatch", "wristwatch", "Watches"), ("a smartwatch", "smartwatch", "Watches"), ("a digital watch", "digital watch", "Watches"),
    ("a smartphone", "smartphone", "Electronics"), ("a laptop computer", "laptop", "Electronics"), ("a pair of earbuds", "earbuds", "Electronics"),
    ("headphones", "headphones", "Electronics"), ("a phone charger", "charger", "Electronics"), ("a scientific calculator", "calculator", "Electronics"),
    ("a USB pen drive", "pen drive", "Electronics"), ("a power bank", "power bank", "Electronics"), ("a tablet", "tablet", "Electronics"),
    ("a student ID card on a lanyard", "ID card", "ID Cards"), ("a plastic card", "card", "ID Cards"),
    ("a textbook", "textbook", "Books"), ("a notebook", "notebook", "Books"),
    ("a backpack", "backpack", "Bags"), ("a handbag", "handbag", "Bags"), ("a laptop bag", "laptop bag", "Bags"),
    ("a bunch of keys", "bunch of keys", "Keys"), ("a key", "key", "Keys"),
    ("a jacket", "jacket", "Clothing"), ("a hoodie", "hoodie", "Clothing"), ("a cap", "cap", "Clothing"), ("a scarf", "scarf", "Clothing"),
    ("a pair of glasses", "pair of glasses", "Accessories"), ("an umbrella", "umbrella", "Accessories"), ("a water bottle", "water bottle", "Accessories"),
    ("a lunch box", "lunch box", "Accessories"), ("a bracelet", "bracelet", "Accessories"), ("a ring", "ring", "Accessories"),
]
_text_cache = {}


def describe_image(path_or_bytes, config=None):
    """Suggest a short description from a photo. Always editable by the user; never invents brands or serial numbers.
    Returns {colour, object, category, description, method, note}."""
    colour = dominant_colour(path_or_bytes)
    out = {"colour": colour.capitalize(), "object": None, "category": None, "description": f"{colour.capitalize()}-coloured item.",
           "method": "colour-only", "note": "Only the colour was detected. Automatic object recognition needs the CLIP model (see README); please describe the item yourself."}
    clip = load_clip() if active_backend(config) == "clip" else None
    if clip is None:
        return out
    try:
        import tempfile
        if isinstance(path_or_bytes, (bytes, bytearray)):
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
                _open(path_or_bytes).save(fh, "PNG")
                path = fh.name
        else:
            path = path_or_bytes
        img_vec = np.asarray(clip.embed_image(path), dtype=np.float32)
        img_vec /= np.linalg.norm(img_vec) or 1.0
        key = id(clip)
        if key not in _text_cache:
            t = np.asarray(clip.embed_texts([f"a photo of {o[0]}" for o in OBJECTS]), dtype=np.float32)
            _text_cache[key] = t / np.linalg.norm(t, axis=1, keepdims=True)
        logits = 100.0 * (_text_cache[key] @ img_vec)           # CLIP's learned temperature is 100
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        i = int(probs.argmax())
        if probs[i] >= 0.30:
            _, phrase, category = OBJECTS[i]
            article = "An" if colour[0] in "aeiou" else "A"
            out.update(object=phrase, category=category, method="clip-zero-shot",
                       description=f"{article} {colour} {phrase}.",
                       note=f"Suggested by the CLIP model with {probs[i]:.0%} confidence. Please check it and add details only you can see (marks, stickers, contents).")
        else:
            out["note"] = "The object type was not recognised with enough confidence; only the colour was detected. Please describe the item yourself."
    except Exception as exc:
        log.warning("description failed: %s", exc)
    return out
