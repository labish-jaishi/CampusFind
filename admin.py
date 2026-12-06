"""Administrator dashboard: students, items, match monitoring, claim verification, analytics, settings."""
import csv
import io
from datetime import date

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

import db
import matching_service as ms
from helpers import admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


def n(sql, *args):
    return db.get_db().execute(sql, args).fetchone()[0]


def last_months(k=6):
    y, m, out = date.today().year, date.today().month, []
    for _ in range(k):
        out.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def chart_data():
    conn, thr = db.get_db(), ms.threshold()
    months = last_months()
    per = lambda tbl: {r["m"]: r["c"] for r in conn.execute(f"SELECT substr(created_at, 1, 7) m, COUNT(*) c FROM {tbl} GROUP BY m")}
    lost_m, found_m = per("lost_items"), per("found_items")
    claims = {r["status"]: r["c"] for r in conn.execute("SELECT status, COUNT(*) c FROM claims GROUP BY status")}
    return {
        "lost_vs_found": [("Lost", n("SELECT COUNT(*) FROM lost_items"), "navy"), ("Found", n("SELECT COUNT(*) FROM found_items"), "sky")],
        "monthly": [(m[5:] + "/" + m[2:4], lost_m.get(m, 0) + found_m.get(m, 0), "navy") for m in months],
        "matches": [("Potential", n("SELECT COUNT(*) FROM matches WHERE score >= ?", thr), "sky"),
                    ("Successful", claims.get("approved", 0) + claims.get("returned", 0), "ok")],
        "claims": [("Pending", claims.get("pending", 0), "pending"), ("Approved", claims.get("approved", 0), "ok"),
                   ("Rejected", claims.get("rejected", 0), "bad"), ("Returned", claims.get("returned", 0), "navy")],
        "returned": [("Lost returned", n("SELECT COUNT(*) FROM lost_items WHERE status = 'returned'"), "navy"),
                     ("Found returned", n("SELECT COUNT(*) FROM found_items WHERE status = 'returned'"), "ok")],
    }


@bp.route("/")
@admin_required
def dashboard():
    thr = ms.threshold()
    stats = {
        "students": n("SELECT COUNT(*) FROM users WHERE role = 'user'"),
        "lost": n("SELECT COUNT(*) FROM lost_items"), "found": n("SELECT COUNT(*) FROM found_items"),
        "matches": n("SELECT COUNT(*) FROM matches WHERE score >= ?", thr),
        "pending": n("SELECT COUNT(*) FROM claims WHERE status = 'pending'"), "approved": n("SELECT COUNT(*) FROM claims WHERE status = 'approved'"),
        "rejected": n("SELECT COUNT(*) FROM claims WHERE status = 'rejected'"),
        "returned": n("SELECT COUNT(*) FROM claims WHERE status = 'returned'"),
    }
    pending = db.get_db().execute("SELECT c.id, c.created_at, f.title, u.name FROM claims c JOIN found_items f ON f.id = c.found_id "
                                  "JOIN users u ON u.id = c.user_id WHERE c.status = 'pending' ORDER BY c.id LIMIT 5").fetchall()
    return render_template("admin/dashboard.html", stats=stats, charts=chart_data(), pending=pending)


@bp.route("/students")
@admin_required
def students():
    rows = db.get_db().execute(
        "SELECT u.*, (SELECT COUNT(*) FROM lost_items WHERE user_id = u.id) AS lost_n, (SELECT COUNT(*) FROM found_items WHERE user_id = u.id) AS found_n "
        "FROM users u ORDER BY u.role DESC, u.id").fetchall()
    return render_template("admin/students.html", rows=rows)


@bp.route("/students/<int:uid>/toggle", methods=["POST"])
@admin_required
def toggle_student(uid):
    conn = db.get_db()
    u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if u is None:
        abort(404)
    if u["role"] == "admin":
        flash("Administrator accounts cannot be disabled here.", "error")
    else:
        conn.execute("UPDATE users SET is_active = 1 - is_active WHERE id = ?", (uid,))
        db.admin_log(g.user["id"], "toggle_user", f"{'disabled' if u['is_active'] else 'enabled'} {u['usn']}")
        conn.commit()
        flash(f"{u['name']} {'disabled' if u['is_active'] else 'enabled'}.", "ok")
    return redirect(url_for("admin.students"))


@bp.route("/items/<kind>")
@admin_required
def items(kind):
    if kind not in db.TABLE:
        abort(404)
    rows = db.get_db().execute(f"SELECT i.*, u.name AS reporter FROM {db.TABLE[kind]} i JOIN users u ON u.id = i.user_id ORDER BY i.id DESC").fetchall()
    return render_template("admin/items.html", kind=kind, rows=rows)


@bp.route("/items/<kind>/<int:item_id>/delete", methods=["POST"])
@admin_required
def delete_item(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT title FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    conn.execute(f"DELETE FROM {db.TABLE[kind]} WHERE id = ?", (item_id,))
    db.admin_log(g.user["id"], "delete_report", f"{kind} #{item_id} '{item['title']}'")
    conn.commit()
    flash("Report removed.", "ok")
    return redirect(url_for("admin.items", kind=kind))


@bp.route("/matches")
@admin_required
def matches():
    rows = db.get_db().execute(
        "SELECT m.*, l.title AS lost_title, lu.name AS lost_user, f.title AS found_title, fu.name AS found_user, f.status AS found_status "
        "FROM matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id "
        "JOIN users lu ON lu.id = l.user_id JOIN users fu ON fu.id = f.user_id ORDER BY m.score DESC").fetchall()
    return render_template("admin/matches.html", rows=rows, threshold=ms.threshold())


@bp.route("/claims")
@admin_required
def claims():
    status = request.args.get("status", "")
    sql = ("SELECT c.id, c.status, c.created_at, f.title, u.name AS claimant FROM claims c JOIN found_items f ON f.id = c.found_id "
           "JOIN users u ON u.id = c.user_id")
    rows = db.get_db().execute(sql + (" WHERE c.status = ?" if status else "") + " ORDER BY c.id DESC", (status,) if status else ()).fetchall()
    return render_template("admin/claims.html", rows=rows, status=status)


@bp.route("/claims/<int:claim_id>")
@admin_required
def verify(claim_id):
    c = db.get_db().execute(
        "SELECT c.*, f.title AS found_title, f.description AS found_desc, f.private_details AS found_private, f.location AS found_location, "
        "f.event_date AS found_date, f.user_id AS finder_id, fu.name AS finder, u.name AS claimant, u.usn AS claimant_usn, u.email AS claimant_email, "
        "l.title AS lost_title FROM claims c JOIN found_items f ON f.id = c.found_id JOIN users fu ON fu.id = f.user_id "
        "JOIN users u ON u.id = c.user_id LEFT JOIN lost_items l ON l.id = c.lost_id WHERE c.id = ?", (claim_id,)).fetchone()
    if c is None:
        abort(404)
    return render_template("admin/verify.html", c=c)


@bp.route("/claims/<int:claim_id>/<action>", methods=["POST"])
@admin_required
def review(claim_id, action):
    if action not in ("approve", "reject", "returned"):
        abort(404)
    conn = db.get_db()
    c = conn.execute("SELECT c.*, f.title, f.user_id AS finder_id FROM claims c JOIN found_items f ON f.id = c.found_id WHERE c.id = ?", (claim_id,)).fetchone()
    if c is None:
        abort(404)
    note = request.form.get("note", "").strip()[:300]
    need = "approved" if action == "returned" else "pending"
    if c["status"] != need:
        flash(f"This claim is {c['status']}; that action is not available.", "error")
        return redirect(url_for("admin.verify", claim_id=claim_id))
    mine, link = f"your claim for '{c['title']}'", url_for("student.my_claims")
    if action == "approve":
        conn.execute("UPDATE claims SET status = 'approved', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (note, claim_id))
        for o in conn.execute("SELECT id, user_id FROM claims WHERE found_id = ? AND status = 'pending' AND id != ?", (c["found_id"], claim_id)).fetchall():
            conn.execute("UPDATE claims SET status = 'rejected', admin_note = 'Another claim was approved for this item.', reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (o["id"],))
            db.notify(o["user_id"], f"{mine.capitalize()} was rejected because another claim was approved.", link)
        conn.execute("UPDATE found_items SET status = 'claimed' WHERE id = ?", (c["found_id"],))
        if c["lost_id"]:
            conn.execute("UPDATE lost_items SET status = 'claimed' WHERE id = ?", (c["lost_id"],))
        db.log_status("found", c["found_id"], "Claim approved by administrator")
        db.notify(c["user_id"], f"{mine.capitalize()} was approved. Please collect the item as instructed by the administrator.", link)
        db.notify(c["finder_id"], f"The claim for your found item '{c['title']}' was approved.", url_for("student.my_reports"))
    elif action == "reject":
        conn.execute("UPDATE claims SET status = 'rejected', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (note, claim_id))
        db.log_status("found", c["found_id"], "Claim rejected by administrator")
        db.notify(c["user_id"], f"{mine.capitalize()} was rejected." + (f" Note: {note}" if note else ""), link)
    else:
        conn.execute("UPDATE claims SET status = 'returned', reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (claim_id,))
        conn.execute("UPDATE found_items SET status = 'returned' WHERE id = ?", (c["found_id"],))
        if c["lost_id"]:
            conn.execute("UPDATE lost_items SET status = 'returned' WHERE id = ?", (c["lost_id"],))
        db.log_status("found", c["found_id"], "Item returned to owner")
        db.notify(c["user_id"], f"The item '{c['title']}' was marked as returned to you.", link)
        db.notify(c["finder_id"], f"Thank you! Your found item '{c['title']}' was returned to its owner.", url_for("student.my_reports"))
    db.admin_log(g.user["id"], f"claim_{action}", f"claim #{claim_id} for '{c['title']}'")
    conn.commit()
    flash(f"Claim {'approved' if action == 'approve' else 'rejected' if action == 'reject' else 'marked as returned'}.", "ok")
    return redirect(url_for("admin.claims"))


@bp.route("/analytics")
@admin_required
def analytics():
    return render_template("admin/analytics.html", charts=chart_data())


@bp.route("/analytics.csv")
@admin_required
def analytics_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["month", "lost_reports", "found_reports"])
    conn = db.get_db()
    for m in last_months(12):
        w.writerow([m, conn.execute("SELECT COUNT(*) FROM lost_items WHERE substr(created_at,1,7) = ?", (m,)).fetchone()[0],
                    conn.execute("SELECT COUNT(*) FROM found_items WHERE substr(created_at,1,7) = ?", (m,)).fetchone()[0]])
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=campusfind_report.csv"})


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    conn = db.get_db()
    if request.method == "POST":
        try:
            pct = int(request.form.get("alert_threshold", ""))
            if not 10 <= pct <= 90:
                raise ValueError
        except ValueError:
            flash("Alert threshold must be a whole number between 10 and 90.", "error")
            return redirect(url_for("admin.settings"))
        db.set_setting("alert_threshold", f"{pct / 100:.2f}")
        db.set_setting("registration_open", "1" if request.form.get("registration_open") else "0")
        db.set_setting("admin_contact", request.form.get("admin_contact", "").strip()[:300])
        db.admin_log(g.user["id"], "update_settings", f"threshold {pct}%")
        conn.commit()
        flash("Settings saved.", "ok")
        return redirect(url_for("admin.settings"))
    import os
    activity = conn.execute("SELECT a.*, u.name FROM admin_activity a JOIN users u ON u.id = a.admin_id ORDER BY a.id DESC LIMIT 30").fetchall()
    return render_template("admin/settings.html", threshold=round(ms.threshold() * 100), reg=db.get_setting("registration_open", "1") == "1",
                           contact=db.get_setting("admin_contact", ""), activity=activity, api_on=bool(os.environ.get("ANTHROPIC_API_KEY")))
