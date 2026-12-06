"""Student-facing pages: dashboard, reporting, browsing, matches, claims, notifications."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import db
import matching_service as ms
from helpers import CATEGORIES, admin_required, login_required, save_image, validate_report
from matcher import text_similarity

bp = Blueprint("student", __name__)


def count(sql, *args):
    return db.get_db().execute(sql, args).fetchone()[0]


@bp.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))
    uid, conn = g.user["id"], db.get_db()
    stats = {
        "lost": count("SELECT COUNT(*) FROM lost_items WHERE user_id = ?", uid),
        "found": count("SELECT COUNT(*) FROM found_items WHERE user_id = ?", uid),
        "matches": len(ms.matches_for_user(uid, ms.threshold())),
        "pending": count("SELECT COUNT(*) FROM claims WHERE user_id = ? AND status = 'pending'", uid),
        "returned": count("SELECT (SELECT COUNT(*) FROM lost_items WHERE user_id = ? AND status = 'returned') + "
                          "(SELECT COUNT(*) FROM found_items WHERE user_id = ? AND status = 'returned')", uid, uid),
    }
    notes = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    return render_template("student/dashboard.html", stats=stats, matches=ms.matches_for_user(uid, ms.threshold())[:3], notes=notes)


@bp.route("/report/<kind>", methods=["GET", "POST"])
@login_required
def report(kind):
    if kind not in db.TABLE:
        abort(404)
    if request.method == "POST":
        clean, errors = validate_report(request.form)
        image = None
        if not errors:
            try:
                image = save_image(request.files.get("image"))
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            conn = db.get_db()
            cur = conn.execute(
                f"INSERT INTO {db.TABLE[kind]} (user_id, title, category, description, image, event_date, location, private_details) VALUES (?,?,?,?,?,?,?,?)",
                (g.user["id"], clean["title"], clean["category"], clean["description"], image, clean["event_date"], clean["location"], clean["private_details"]))
            db.log_status(kind, cur.lastrowid, f"Reported as {kind} by {g.user['name']}")
            alerts = ms.refresh_matches(kind, cur.lastrowid)
            conn.commit()
            flash("Report submitted." + (f" {alerts} potential match alert(s) were sent." if alerts else ""), "ok")
            return redirect(url_for("student.report_detail", kind=kind, item_id=cur.lastrowid))
    from datetime import date
    return render_template("student/report.html", kind=kind, form=request.form, today=date.today().isoformat())


@bp.route("/browse")
def browse():
    a = request.args
    sql, params = "SELECT f.*, u.name AS reporter FROM found_items f JOIN users u ON u.id = f.user_id WHERE 1=1", []
    status = a.get("status", "open")
    if a.get("q", "").strip():
        sql += " AND (f.title LIKE ? OR f.description LIKE ? OR f.location LIKE ?)"
        params += [f"%{a['q'].strip()}%"] * 3
    if a.get("category") in CATEGORIES:
        sql += " AND f.category = ?"; params.append(a["category"])
    if a.get("location", "").strip():
        sql += " AND f.location LIKE ?"; params.append(f"%{a['location'].strip()}%")
    if a.get("date_from"):
        sql += " AND f.event_date >= ?"; params.append(a["date_from"])
    if a.get("date_to"):
        sql += " AND f.event_date <= ?"; params.append(a["date_to"])
    if status in ("open", "claimed", "returned"):
        sql += " AND f.status = ?"; params.append(status)
    rows = db.get_db().execute(sql + " ORDER BY f.event_date DESC, f.id DESC", params).fetchall()   # private_details is never rendered
    return render_template("browse.html", items=rows, a=a, status=status)


@bp.route("/found/<int:item_id>")
def found_detail(item_id):
    item = db.get_db().execute("SELECT f.*, u.name AS reporter FROM found_items f JOIN users u ON u.id = f.user_id WHERE f.id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    my_lost, my_claim = [], None
    if g.user:
        my_lost = db.get_db().execute("SELECT id, title FROM lost_items WHERE user_id = ? AND status = 'open' AND category = ?", (g.user["id"], item["category"])).fetchall()
        my_claim = db.get_db().execute("SELECT * FROM claims WHERE found_id = ? AND user_id = ? ORDER BY id DESC", (item_id, g.user["id"])).fetchone()
    history = db.get_db().execute("SELECT * FROM item_status_history WHERE kind = 'found' AND item_id = ? ORDER BY id", (item_id,)).fetchall()
    return render_template("found_detail.html", item=item, my_lost=my_lost, my_claim=my_claim, history=history)


@bp.route("/my-reports")
@login_required
def my_reports():
    conn = db.get_db()
    lost = conn.execute("SELECT * FROM lost_items WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)).fetchall()
    found = conn.execute("SELECT * FROM found_items WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)).fetchall()
    return render_template("student/my_reports.html", lost=lost, found=found)


@bp.route("/report-detail/<kind>/<int:item_id>")
@login_required
def report_detail(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    item = db.get_db().execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None or (item["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        abort(404)      # other students cannot even tell the report exists, so private details cannot leak
    col = "lost_id" if kind == "lost" else "found_id"
    matches = [m for m in ms.matches_for_user(item["user_id"]) if m[col] == item_id]
    history = db.get_db().execute("SELECT * FROM item_status_history WHERE kind = ? AND item_id = ? ORDER BY id", (kind, item_id)).fetchall()
    return render_template("student/report_detail.html", kind=kind, item=item, matches=matches, history=history)


@bp.route("/my-reports/<kind>/<int:item_id>/delete", methods=["POST"])
@login_required
def withdraw(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ? AND user_id = ?", (item_id, g.user["id"])).fetchone()
    if item is None:
        abort(404)
    if item["status"] != "open":
        flash("Only open reports can be withdrawn.", "error")
    else:
        conn.execute(f"DELETE FROM {db.TABLE[kind]} WHERE id = ?", (item_id,))
        conn.commit()
        flash("Report withdrawn.", "ok")
    return redirect(url_for("student.my_reports"))


@bp.route("/matches")
@login_required
def matches():
    return render_template("student/matches.html", matches=ms.matches_for_user(g.user["id"]), threshold=ms.threshold())


@bp.route("/found/<int:item_id>/claim", methods=["POST"])
@login_required
def claim(item_id):
    conn = db.get_db()
    item = conn.execute("SELECT * FROM found_items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    explanation, proof = request.form.get("explanation", "").strip(), request.form.get("proof", "").strip()
    lost_id = request.form.get("lost_id", "")
    lost = None
    if lost_id:
        lost = conn.execute("SELECT * FROM lost_items WHERE id = ? AND user_id = ?", (lost_id if lost_id.isdigit() else -1, g.user["id"])).fetchone()
    err = None
    if item["status"] != "open":
        err = "Only open found items can be claimed."
    elif item["user_id"] == g.user["id"]:
        err = "You cannot claim an item you reported."
    elif lost_id and lost is None:
        err = "Choose one of your own lost reports, or leave it blank."
    elif len(explanation) < 10 or len(proof) < 10:
        err = "Explain why the item is yours and give private proof (at least 10 characters each)."
    elif len(explanation) > 1000 or len(proof) > 1000:
        err = "Explanation and proof must be under 1000 characters."
    elif conn.execute("SELECT 1 FROM claims WHERE found_id = ? AND user_id = ? AND status = 'pending'", (item_id, g.user["id"])).fetchone():
        err = "You already have a pending claim for this item."
    if err:
        flash(err, "error")
    else:
        sim = text_similarity(proof, item["private_details"] or "")      # advisory, shown to administrators only
        conn.execute("INSERT INTO claims (found_id, lost_id, user_id, explanation, proof, proof_similarity) VALUES (?,?,?,?,?,?)",
                     (item_id, lost["id"] if lost else None, g.user["id"], explanation, proof, sim))
        db.log_status("found", item_id, f"Claim submitted by {g.user['name']}")
        db.notify(item["user_id"], f"Someone submitted a claim for the found item '{item['title']}'. An administrator will verify it.", url_for("student.my_reports"))
        db.notify_admins(f"New claim by {g.user['name']} for '{item['title']}' is waiting for verification.", url_for("admin.claims"))
        conn.commit()
        flash("Claim submitted. An administrator will verify it; you will be notified.", "ok")
    return redirect(url_for("student.found_detail", item_id=item_id))


@bp.route("/my-claims")
@login_required
def my_claims():
    rows = db.get_db().execute("SELECT c.id, c.status, c.created_at, c.reviewed_at, c.admin_note, f.title, f.id AS found_id FROM claims c "
                               "JOIN found_items f ON f.id = c.found_id WHERE c.user_id = ? ORDER BY c.id DESC", (g.user["id"],)).fetchall()
    return render_template("student/my_claims.html", claims=rows)


@bp.route("/notifications", methods=["GET", "POST"])
@login_required
def notifications():
    conn = db.get_db()
    if request.method == "POST":
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
        conn.commit()
        return redirect(url_for("student.notifications"))
    rows = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],)).fetchall()
    return render_template("student/notifications.html", rows=rows)


@bp.route("/chatbot")
def chatbot_page():
    return render_template("student/chatbot.html")
