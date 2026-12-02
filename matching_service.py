"""Glue between the database and the matcher: candidate search and match alerts."""
from matcher import rank_matches

NOTIFY_THRESHOLD = 0.30   # only strong matches trigger an alert


def candidate_matches(conn, item, min_score=0.1):
    """Rank open items of the opposite kind. Metadata filters run first (same category,
    and a found item cannot predate the loss)."""
    opposite = "found" if item["kind"] == "lost" else "lost"
    date_clause = "event_date >= ?" if item["kind"] == "lost" else "event_date <= ?"
    rows = conn.execute(
        f"SELECT * FROM items WHERE kind = ? AND status = 'open' AND category = ? AND {date_clause}",
        (opposite, item["category"], item["event_date"])).fetchall()
    return rank_matches(item, rows, min_score=min_score)


def notify_matches(conn, item_id):
    """Alert the owners of both items when a new report strongly matches an existing one."""
    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    sent = 0
    for other, score in candidate_matches(conn, item, min_score=NOTIFY_THRESHOLD):
        if other["user_id"] == item["user_id"]:
            continue
        for mine, theirs in ((item, other), (other, item)):
            msg = (f"Possible match ({score:.0%}) for your {mine['kind']} report '{mine['title']}': "
                   f"{theirs['kind']} report '{theirs['title']}'")
            conn.execute("INSERT INTO notifications (user_id, item_id, message) VALUES (?,?,?)",
                         (mine["user_id"], mine["id"], msg))
            sent += 1
    return sent
