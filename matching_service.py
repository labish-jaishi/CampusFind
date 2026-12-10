"""Glue between the database and the matchers: candidate search, combined scoring, stored matches, automatic alerts.

Score = CONTENT similarity, nudged by a few facts about the reports:

    content = (1 - w) * text_similarity + w * image_similarity        w = 0.5 (CLIP) | 0.2 (basic colour/layout) | 0 (no photo / backend off)
    overall = content + category + colour + brand + location + date adjustments, clamped to 0..1

The adjustments are small and bounded (see ADJUST) so a matching location or date can never turn a poor description into a
strong match. A score only SUGGESTS that two reports may belong together; it never establishes ownership.
"""
from datetime import date

from flask import current_app, url_for

import db
import imaging
from campus import COLOR_FAMILY
from matcher import normalize, rank_matches

MIN_STORE = 0.10          # matches below this are not stored
IMAGE_WEIGHT = {"clip": 0.5, "basic": 0.2}
ADJUST = {"category_no": -0.15, "color_yes": 0.05, "color_no": -0.10, "brand_yes": 0.05, "brand_no": -0.10, "location_yes": 0.03, "location_no": -0.03}
CROSS_CATEGORY_MIN_IMAGE = 0.85      # CLIP only: a photo this similar may be suggested even if the categories differ


def threshold():
    try:
        return float(db.get_setting("alert_threshold", "0.30"))
    except ValueError:
        return 0.30


def backend():
    return imaging.active_backend(current_app.config)


def process_images(kind, item_id):
    """Compute and store embeddings for all photos of a report (called after upload and lazily before matching)."""
    imaging.ensure_embeddings(db.get_db(), kind, item_id, current_app.config["UPLOAD_FOLDER"], backend())


# ------------------------------------------------------------------ structured comparisons (None = unknown)
def _s(row, key):
    try:
        return (row[key] or "").strip().lower()
    except (KeyError, IndexError):
        return ""


def category_match(a, b):
    return _s(a, "category") == _s(b, "category")


def color_match(a, b):
    ca, cb = _s(a, "color"), _s(b, "color")
    if not ca or not cb:
        return None
    return COLOR_FAMILY.get(ca, ca) == COLOR_FAMILY.get(cb, cb)


def brand_match(a, b):
    ba, bb = _s(a, "brand"), _s(b, "brand")
    if not ba or not bb:
        return None
    return ba == bb or ba in bb or bb in ba


def location_match(a, b):
    if _s(a, "building") and _s(b, "building"):
        return _s(a, "building") == _s(b, "building")
    if _s(a, "location_type") and _s(b, "location_type"):
        return _s(a, "location_type") == _s(b, "location_type")
    stop = {"near", "the", "main", "of", "in", "at"}
    wa, wb = set(normalize(_s(a, "location")).split()) - stop, set(normalize(_s(b, "location")).split()) - stop
    return bool(wa & wb)


def date_gap(lost, found):
    try:
        return (date.fromisoformat(found["event_date"]) - date.fromisoformat(lost["event_date"])).days
    except (ValueError, TypeError, KeyError):
        return None


def date_adjust(gap):
    if gap is None:
        return 0.0
    return 0.02 if gap <= 2 else 0.0 if gap <= 7 else -0.03 if gap <= 30 else -0.06


def date_score(gap):
    if gap is None:
        return None
    return 1.0 if gap <= 2 else 0.7 if gap <= 7 else 0.4 if gap <= 30 else 0.1


def score_pair(conn, lost, found, text_score, be):
    """All components for one lost/found pair plus the overall score. Image similarity is None when it could not be calculated."""
    img = imaging.pair_score(conn, lost["id"], found["id"], be)
    w = IMAGE_WEIGHT.get(be, 0.0) if img else 0.0
    content = (1 - w) * text_score + w * (img[0] if img else 0.0)
    cat, col, brd, loc = category_match(lost, found), color_match(lost, found), brand_match(lost, found), location_match(lost, found)
    gap = date_gap(lost, found)
    adj = (0 if cat else ADJUST["category_no"]) + (0 if col is None else ADJUST["color_yes"] if col else ADJUST["color_no"]) \
        + (0 if brd is None else ADJUST["brand_yes"] if brd else ADJUST["brand_no"]) + (ADJUST["location_yes"] if loc else ADJUST["location_no"]) + date_adjust(gap)
    return {"score": max(0.0, min(1.0, content + adj)), "text_score": text_score, "image_score": img[0] if img else None,
            "image_method": img[2] if img else None, "category_match": int(cat), "location_match": int(loc),
            "color_match": None if col is None else int(col), "brand_match": None if brd is None else int(brd), "date_score": date_score(gap)}


# ------------------------------------------------------------------ matching
def _text_scores(item, rows):
    ranked = rank_matches(item, rows, min_score=0.0, top_n=max(len(rows), 1))
    return {c["id"]: s for c, s in ranked}


MATCH_COLS = ("score", "text_score", "image_score", "image_method", "category_match", "location_match", "color_match", "brand_match", "date_score")


def refresh_matches(kind, item_id):
    """Compare a live report with the open reports of the opposite kind, store the matches and alert both owners automatically."""
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None or item["verification"] != "verified" or not item["is_active"] or item["hidden"] or item["status"] != "open":
        return 0          # unverified, inactive or closed reports are never matched or advertised
    be = backend()
    other_kind = "found" if kind == "lost" else "lost"
    date_clause = "event_date >= ?" if kind == "lost" else "event_date <= ?"      # a found item cannot predate the loss
    base = (f"SELECT * FROM {db.TABLE[other_kind]} WHERE status = 'open' AND verification = 'verified' AND is_active = 1 AND hidden = 0 "
            f"AND {date_clause} AND user_id != ?")
    rows = conn.execute(base + " AND category = ?", (item["event_date"], item["user_id"], item["category"])).fetchall()
    process_images(kind, item_id)
    for r in rows:
        process_images(other_kind, r["id"])
    if be == "clip":       # a very similar PHOTO may be suggested even when the owner picked another category
        for r in conn.execute(base + " AND category != ?", (item["event_date"], item["user_id"], item["category"])).fetchall():
            process_images(other_kind, r["id"])
            pair = (item["id"], r["id"]) if kind == "lost" else (r["id"], item["id"])
            img = imaging.pair_score(conn, pair[0], pair[1], be)
            if img and img[0] >= CROSS_CATEGORY_MIN_IMAGE:
                rows.append(r)
    texts = _text_scores(item, rows)
    scored = []
    for other in rows:
        lost, found = (item, other) if kind == "lost" else (other, item)
        comp = score_pair(conn, lost, found, texts.get(other["id"], 0.0), be)
        if comp["score"] >= MIN_STORE:
            scored.append((other, comp))
    scored.sort(key=lambda t: -t[1]["score"])
    alerts = 0
    for other, comp in scored[:10]:
        lost, found = (item, other) if kind == "lost" else (other, item)
        cur = conn.execute(f"INSERT OR IGNORE INTO matches (lost_id, found_id, {', '.join(MATCH_COLS)}, updated_at) VALUES (?, ?, {', '.join('?' * len(MATCH_COLS))}, CURRENT_TIMESTAMP)",
                           (lost["id"], found["id"], *[comp[c] for c in MATCH_COLS]))
        if cur.rowcount:
            if comp["score"] >= threshold():
                notify_match(conn, cur.lastrowid, lost, found, comp["score"])
                alerts += 1
        else:
            conn.execute("UPDATE matches SET " + ", ".join(f"{c} = ?" for c in MATCH_COLS) + ", updated_at = CURRENT_TIMESTAMP WHERE lost_id = ? AND found_id = ?",
                         (*[comp[c] for c in MATCH_COLS], lost["id"], found["id"]))
    return alerts


def notify_match(conn, match_id, lost, found, score):
    """Both people are told automatically; nothing private is included and the link opens the match page."""
    link = url_for("student.match_detail", match_id=match_id)
    db.notify(lost["user_id"], f"Good news! Someone has reported an item that may match your missing belonging. Potential match: {score:.0%} for '{lost['title']}'.", link, "match")
    db.notify(found["user_id"], f"Your found item may match an existing lost-item report. Potential match: {score:.0%} for '{found['title']}'.", link, "match")
    db.log_status("lost", lost["id"], f"Possible match detected ({score:.0%})")
    db.log_status("lost", lost["id"], "Owner notified")
    db.log_status("found", found["id"], f"Possible match detected ({score:.0%})")
    db.log_status("found", found["id"], "Finder notified")


MATCH_SELECT = (
    "SELECT m.*, l.title AS lost_title, l.location AS lost_location, l.event_date AS lost_date, l.image AS lost_image, l.user_id AS lost_user, l.building AS lost_building, "
    "l.location_type AS lost_location_type, l.floor AS lost_floor, l.room AS lost_room, l.color AS lost_color, l.brand AS lost_brand, l.description AS lost_description, "
    "f.title AS found_title, f.location AS found_location, f.event_date AS found_date, f.image AS found_image, f.user_id AS found_user, f.building AS found_building, "
    "f.location_type AS found_location_type, f.floor AS found_floor, f.room AS found_room, f.color AS found_color, f.brand AS found_brand, f.description AS found_description, "
    "f.status AS found_status, l.status AS lost_status, f.created_at AS found_created_at, l.created_at AS lost_created_at "
    "FROM matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id ")      # private_details is never selected


def matches_for_user(user_id, min_score=0.0):
    """Stored matches involving the user's reports; private details are NOT selected."""
    return db.get_db().execute(
        MATCH_SELECT + "WHERE (l.user_id = ? OR f.user_id = ?) AND m.score >= ? AND m.review != 'dismissed' AND l.verification = 'verified' AND f.verification = 'verified' "
        "AND l.hidden = 0 AND f.hidden = 0 ORDER BY m.score DESC", (user_id, user_id, min_score)).fetchall()


# ------------------------------------------------------------------ duplicate detection
def find_duplicates(kind, user_id, clean, min_score=0.70, exclude_id=None):
    """Existing live reports of the same kind that look almost identical (the user's own or somebody else's). Returns [(row, score)]."""
    rows = db.get_db().execute(
        f"SELECT id, title, description, location, user_id, created_at FROM {db.TABLE[kind]} WHERE category = ? AND is_active = 1 AND hidden = 0 AND status = 'open' "
        f"AND (verification = 'verified' OR user_id = ?) AND created_at >= datetime('now', '-30 days') AND id != ?", (clean["category"], user_id, exclude_id or -1)).fetchall()
    target = {"title": clean["title"], "description": clean["description"], "location": clean["location"]}
    return rank_matches(target, rows, min_score=min_score, top_n=3)
