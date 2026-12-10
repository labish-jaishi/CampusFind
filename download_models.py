"""One-time download of the CLIP image/text models (about 350 MB) used for AI image matching.
Run once while you have internet:   python download_models.py
The models are stored in instance/models (or CAMPUSFIND_MODEL_DIR) and the web app then works fully offline.
Without this step CampusFind still works: image similarity falls back to the basic colour/layout comparison and says so."""
import sys

import imaging

try:
    clip = imaging.ClipBackend(allow_download=True)
    clip.embed_texts(["a photo of a wallet"])          # also fetches the text model used for photo descriptions
except Exception as exc:
    sys.exit(f"Download failed: {exc}\nCheck your internet connection and that `pip install fastembed` has been run.")
print("CLIP models are ready in", imaging.MODEL_DIR)
