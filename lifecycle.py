"""Automatic expiration of old reports (configurable in System Settings) and renewal by the owner."""
import time

from flask import current_app, url_for

import db


def expiry_days():
    try:
        return max(0, int(db.get_setting("expiry_days", "60")))
    except ValueError:
        return 60


def expire_old_reports():
    """Mark open reports inactive once they are older than `expiry_days` (0 = never). Returns how many were closed."""
    days, conn, n = expiry_days(), db.get_db(), 0
    if days <= 0:
        return 0
    for kind, tbl in db.TABLE.items():
        rows = conn.execute(f"SELECT id, user_id, title FROM {tbl} WHERE status = 'open' AND is_active = 1 AND verification = 'verified' "
                            f"AND COALESCE(renewed_at, created_at) < datetime('now', ?)", (f"-{days} days",)).fetchall()
        for r in rows:
            conn.execute(f"UPDATE {tbl} SET is_active = 0, outcome = 'expired', closed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (r["id"],))
            db.log_status(kind, r["id"], f"Report became inactive after {days} days (CLOSED). The owner can renew it.")
            db.notify(r["user_id"], f"Your {kind} report '{r['title']}' is now inactive after {days} days. Renew it if you still need it.",
                      url_for("student.report_detail", kind=kind, item_id=r["id"]), "system")
            n += 1
    if n:
        conn.commit()
    return n


def maybe_expire():
    """Run the expiry check at most every 10 minutes per process (called from dashboards; no scheduler needed)."""
    now, last = time.time(), current_app.extensions.get("last_expiry_check", 0)
    if now - last < 600:
        return 0
    current_app.extensions["last_expiry_check"] = now
    return expire_old_reports()
