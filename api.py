"""Small JSON endpoints used by the forms: photo description, search suggestions and live duplicate warnings.
They return only public information (never private details, contact data or other people's proof)."""
import re
import time

from flask import Blueprint, current_app, g, jsonify, request, url_for

import db
import imaging
import matching_service as ms
from campus import BUILDINGS, LOCATION_TYPES
from helpers import CATEGORIES, MAX_PHOTO_BYTES, image_type, login_required
from matcher import SYNONYMS
from helpers import validate_report

bp = Blueprint("api", __name__, url_prefix="/api")


def _limited(name, limit=20):
    now, store = time.time(), current_app.extensions.setdefault("api_hits", {})
    key = (name, g.user["id"] if g.user else request.remote_addr)
    hits = [t for t in store.get(key, []) if now - t < 60]
    store[key] = hits + [now]
    return len(hits) >= limit


@bp.route("/describe-image", methods=["POST"])
@login_required
def describe_image():
    """AI-assisted description of an uploaded photo. The photo is analysed in memory and not stored."""
    if _limited("describe"):
        return jsonify(error="Please wait a moment before trying again."), 429
    f = request.files.get("image")
    if not f or not f.filename:
        return jsonify(error="Choose a photo first."), 400
    data = f.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES or image_type(data[:12]) is None:
        return jsonify(error="That is not a valid PNG, JPG or WEBP image under 4 MB."), 400
    try:
        return jsonify(imaging.describe_image(data, current_app.config))
    except Exception:
        return jsonify(error="The photo could not be analysed. Please describe the item yourself."), 422


@bp.route("/suggest")
def suggest():
    """Search suggestions: categories, locations and keywords taken from public item titles and the synonym list."""
    q = re.sub(r"[^a-z0-9 ]", "", request.args.get("q", "").lower()).strip()
    if len(q) < 2:
        return jsonify(categories=[], keywords=[], locations=[])
    words = set(SYNONYMS) | set(SYNONYMS.values())
    for tbl in db.TABLE.values():
        for r in db.get_db().execute(f"SELECT title FROM {tbl} WHERE verification = 'verified' AND hidden = 0 ORDER BY id DESC LIMIT 200"):
            words |= {w for w in re.findall(r"[a-z]{3,}", r["title"].lower())}
    return jsonify(categories=[c for c in CATEGORIES if q in c.lower()][:5], keywords=sorted(w for w in words if w.startswith(q))[:8],
                   locations=[x for x in LOCATION_TYPES + BUILDINGS if q in x.lower()][:6])


@bp.route("/duplicate-check", methods=["POST"])
@login_required
def duplicate_check():
    kind = request.form.get("kind", "")
    if kind not in db.TABLE:
        return jsonify(duplicates=[]), 400
    f = request.form.copy()
    f.setdefault("event_date", "2000-01-01")
    clean, _ = validate_report(f)
    if len(clean["title"]) < 3 or len(clean["description"]) < 10 or clean["category"] not in CATEGORIES:
        return jsonify(duplicates=[])
    clean["location"] = clean["location"] or clean["location_type"] or "campus"
    found = ms.find_duplicates(kind, g.user["id"], clean)
    page = "student.found_detail" if kind == "found" else "student.lost_detail"
    return jsonify(duplicates=[{"title": r["title"], "score": round(s * 100), "mine": r["user_id"] == g.user["id"], "url": url_for(page, item_id=r["id"])} for r, s in found])
