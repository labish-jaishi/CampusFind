"""Creating, updating and photographing lost/found reports (shared by the web routes, the seed script and the tests)."""
import db
import matching_service as ms
from helpers import delete_image


def verification_for_new_report():
    """'pending' only when the administrator turned on report approval in System Settings (the CampusFind 2.0 behaviour)."""
    return "pending" if db.get_setting("require_report_verification", "0") == "1" else "verified"


def create_item(kind, user_id, clean, verification=None):
    cur = db.get_db().execute(
        f"INSERT INTO {db.TABLE[kind]} (user_id, title, category, description, event_date, event_time, location, location_type, building, floor, room, color, brand, "
        "is_valuable, private_details, verification, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, CURRENT_TIMESTAMP)",
        (user_id, clean["title"], clean["category"], clean["description"], clean["event_date"], clean.get("event_time"), clean["location"], clean.get("location_type"),
         clean.get("building"), clean.get("floor"), clean.get("room"), clean.get("color"), clean.get("brand"), clean.get("is_valuable", 0), clean.get("private_details"),
         verification or verification_for_new_report()))
    return cur.lastrowid


def attach_images(kind, item_id, names):
    conn = db.get_db()
    pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM item_images WHERE kind = ? AND item_id = ?", (kind, item_id)).fetchone()[0]
    for i, name in enumerate(names):
        conn.execute("INSERT INTO item_images (kind, item_id, filename, position) VALUES (?,?,?,?)", (kind, item_id, name, pos + i))
    sync_primary(kind, item_id)
    ms.process_images(kind, item_id)


def sync_primary(kind, item_id):
    """items.image keeps the first photo so every older page and query still works."""
    first = db.get_db().execute("SELECT filename FROM item_images WHERE kind = ? AND item_id = ? ORDER BY position, id LIMIT 1", (kind, item_id)).fetchone()
    db.get_db().execute(f"UPDATE {db.TABLE[kind]} SET image = ? WHERE id = ?", (first["filename"] if first else None, item_id))


def remove_images(kind, item_id, image_ids=None):
    """Delete some (or all) photos of a report, including the files on disk."""
    conn = db.get_db()
    rows = conn.execute("SELECT id, filename FROM item_images WHERE kind = ? AND item_id = ?", (kind, item_id)).fetchall()
    for r in rows:
        if image_ids is None or r["id"] in image_ids:
            conn.execute("DELETE FROM item_images WHERE id = ?", (r["id"],))
            delete_image(r["filename"])
    sync_primary(kind, item_id)


def delete_item_files(kind, item_id):
    """Remove the photo files of a report that is about to be deleted (item_images rows are removed explicitly)."""
    conn = db.get_db()
    for r in conn.execute("SELECT filename FROM item_images WHERE kind = ? AND item_id = ?", (kind, item_id)).fetchall():
        delete_image(r["filename"])
    conn.execute("DELETE FROM item_images WHERE kind = ? AND item_id = ?", (kind, item_id))
    conn.execute("DELETE FROM item_flags WHERE kind = ? AND item_id = ?", (kind, item_id))
    conn.execute("DELETE FROM item_status_history WHERE kind = ? AND item_id = ?", (kind, item_id))
