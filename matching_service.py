"""Glue between the database and the matcher: candidate search, stored matches and match alerts."""
from flask import url_for

import db
from matcher import rank_matches

MIN_STORE = 0.10   # matches below this are not stored


def threshold():
    try:
        return float(db.get_setting("alert_threshold", "0.30"))
    except ValueError:
        return 0.30


def refresh_matches(kind, item_id):
    """Compare a new report with open reports of the opposite kind, store matches, alert both owners."""
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    other_kind = "found" if kind == "lost" else "lost"
    date_clause = "event_date >= ?" if kind == "lost" else "event_date <= ?"      # a found item cannot predate the loss
    rows = conn.execute(f"SELECT * FROM {db.TABLE[other_kind]} WHERE status = 'open' AND category = ? AND {date_clause} AND user_id != ?",
                        (item["category"], item["event_date"], item["user_id"])).fetchall()
    alerts = 0
    for other, score in rank_matches(item, rows, min_score=MIN_STORE, top_n=10):
        lost, found = (item, other) if kind == "lost" else (other, item)
        cur = conn.execute("INSERT OR IGNORE INTO matches (lost_id, found_id, score) VALUES (?, ?, ?)", (lost["id"], found["id"], score))
        if cur.rowcount and score >= threshold():
            link = url_for("student.matches")
            db.notify(lost["user_id"], f"Potential match ({score:.0%}): your lost '{lost['title']}' may match a found '{found['title']}'.", link)
            db.notify(found["user_id"], f"Potential match ({score:.0%}): the found '{found['title']}' may match a lost '{lost['title']}'.", link)
            alerts += 1
    return alerts


def matches_for_user(user_id, min_score=0.0):
    """Stored matches involving the user's reports; private details are NOT selected."""
    return db.get_db().execute(
        "SELECT m.*, l.title AS lost_title, l.location AS lost_location, l.event_date AS lost_date, l.image AS lost_image, l.user_id AS lost_user,"
        " f.title AS found_title, f.location AS found_location, f.event_date AS found_date, f.image AS found_image, f.user_id AS found_user,"
        " f.status AS found_status, l.status AS lost_status"
        " FROM matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id"
        " WHERE (l.user_id = ? OR f.user_id = ?) AND m.score >= ? ORDER BY m.score DESC", (user_id, user_id, min_score)).fetchall()
