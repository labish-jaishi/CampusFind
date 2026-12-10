"""Ownership claims and the one-time handover: who must review a claim, approval, QR/code handover and final return."""
import secrets

from flask import url_for

import db

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O/1/I so a code can be read aloud


def new_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def claim_mode():
    return db.get_setting("claim_mode", "peer")


def flag_reason(conn, found, claimant_id, ignore_claim_id=None):
    """Why a claim needs an administrator, or None for an ordinary claim (which the finder simply reviews)."""
    if found["is_valuable"]:
        return "The finder marked this item as valuable or sensitive."
    cats = [c.strip() for c in db.get_setting("review_categories", "").split(",") if c.strip()]
    if found["category"] in cats:
        return f"{found['category']} items are reviewed by an administrator."
    if conn.execute("SELECT 1 FROM claims WHERE found_id = ? AND status = 'pending' AND user_id != ? AND id != ?", (found["id"], claimant_id, ignore_claim_id or -1)).fetchone():
        return "More than one person claimed this item."
    if conn.execute("SELECT COUNT(*) FROM claims WHERE user_id = ? AND created_at >= datetime('now', '-1 day') AND id != ?", (claimant_id, ignore_claim_id or -1)).fetchone()[0] >= 3:
        return "Unusually many claims from the same account in 24 hours."
    return None


def flag_claims_for_found(conn, found_id, reason):
    conn.execute("UPDATE claims SET needs_admin = 1, flag_reason = COALESCE(flag_reason, ?) WHERE found_id = ? AND status = 'pending'", (reason, found_id))


def approve(conn, claim_id, found_id, lost_id, claimant_id, finder_id, title, note, by):
    """Approve one claim (by the finder or an administrator): reject rivals, mark items claimed, create the handover, notify everyone."""
    mine, link = f"your claim for '{title}'", url_for("handover.view", claim_id=claim_id)
    conn.execute("UPDATE claims SET status = 'approved', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP, approved_at = CURRENT_TIMESTAMP, decided_by = ?, needs_admin = 0, "
                 "disputed = 0 WHERE id = ?", (note, by, claim_id))
    for o in conn.execute("SELECT id, user_id FROM claims WHERE found_id = ? AND status = 'pending' AND id != ?", (found_id, claim_id)).fetchall():
        conn.execute("UPDATE claims SET status = 'rejected', admin_note = 'Another claim was approved for this item.', reviewed_at = CURRENT_TIMESTAMP, needs_admin = 0 WHERE id = ?", (o["id"],))
        db.notify(o["user_id"], f"{mine.capitalize()} was rejected because another claim was approved.", url_for("student.my_claims"), "claim")
    conn.execute("UPDATE found_items SET status = 'claimed', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (found_id,))
    if lost_id:
        conn.execute("UPDATE lost_items SET status = 'claimed', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (lost_id,))
        db.log_status("lost", lost_id, "Matched with a found item and approved by " + ("the administrator" if by == "admin" else "the finder"))
    db.log_status("found", found_id, "Claim approved by " + ("administrator" if by == "admin" else "the finder") + " (handover pending)")
    ensure_handover(conn, claim_id)
    db.notify(claimant_id, f"{mine.capitalize()} was approved. Open the handover page, meet the finder and confirm the return with your code.", link, "handover")
    db.notify(finder_id, f"The owner of your found item '{title}' was verified. Meet them to hand it over and confirm it in CampusFind.", link, "handover")


def ensure_handover(conn, claim_id):
    row = conn.execute("SELECT * FROM handovers WHERE claim_id = ?", (claim_id,)).fetchone()
    if row:
        return row["id"]
    hid = conn.execute("INSERT INTO handovers (claim_id, code, token) VALUES (?, ?, ?)", (claim_id, new_code(), secrets.token_urlsafe(24))).lastrowid
    conn.execute("INSERT INTO handover_events (handover_id, event) VALUES (?, 'created')", (hid,))
    return hid


def handover_event(conn, handover_id, user_id, event):
    conn.execute("INSERT INTO handover_events (handover_id, user_id, event) VALUES (?, ?, ?)", (handover_id, user_id, event))


def complete(conn, claim_id, by="both"):
    """Final step: both parties confirmed (or an administrator overrode). Records the final date and time and the full history."""
    c = conn.execute("SELECT c.*, f.title, f.user_id AS finder_id FROM claims c JOIN found_items f ON f.id = c.found_id WHERE c.id = ?", (claim_id,)).fetchone()
    h = conn.execute("SELECT id FROM handovers WHERE claim_id = ?", (claim_id,)).fetchone()
    if h:
        conn.execute("UPDATE handovers SET status = 'completed', completed_at = CURRENT_TIMESTAMP WHERE id = ?", (h["id"],))
        handover_event(conn, h["id"], None, "completed" if by == "both" else "completed_by_admin")
    conn.execute("UPDATE claims SET status = 'returned', returned_at = CURRENT_TIMESTAMP, reviewed_at = COALESCE(reviewed_at, CURRENT_TIMESTAMP) WHERE id = ?", (claim_id,))
    conn.execute("UPDATE found_items SET status = 'returned', returned_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (c["found_id"],))
    db.log_status("found", c["found_id"], "Handover confirmed" + (" by both parties" if by == "both" else " by the administrator"))
    db.log_status("found", c["found_id"], "Item returned to owner")
    if c["lost_id"]:
        conn.execute("UPDATE lost_items SET status = 'returned', returned_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (c["lost_id"],))
        db.log_status("lost", c["lost_id"], "Handover confirmed" + (" by both parties" if by == "both" else " by the administrator"))
        db.log_status("lost", c["lost_id"], "Item returned to owner")
    db.notify(c["user_id"], f"The item '{c['title']}' was marked as returned to you.", url_for("student.my_claims"), "handover")
    db.notify(c["finder_id"], f"Thank you! Your found item '{c['title']}' was returned to its owner.", url_for("student.my_reports"), "handover")
