"""Administrator dashboard: students, items, match monitoring, claim verification, analytics, settings."""
import csv
import io
from datetime import date

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

import claims_service as cs
import db
import imaging
import items_service as its
import lifecycle
import matching_service as ms
import status as st
from campus import LOCATION_TYPES
from helpers import USER_TYPES, admin_required, delete_image
from matcher import text_similarity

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


def top_counts(sql, limit=6):
    return [(r[0], r[1]) for r in db.get_db().execute(sql + f" LIMIT {limit}").fetchall()]


def insights():
    """Descriptive statistics from the stored reports (not a prediction): what is lost most often and where."""
    cat = top_counts("SELECT category, COUNT(*) c FROM (SELECT category FROM lost_items UNION ALL SELECT category FROM found_items) GROUP BY category ORDER BY c DESC")
    loc = top_counts("SELECT COALESCE(NULLIF(building, ''), NULLIF(location_type, ''), location) l, COUNT(*) c FROM (SELECT building, location_type, location FROM lost_items UNION ALL SELECT building, location_type, location FROM found_items) GROUP BY l ORDER BY c DESC")
    lost_cat = top_counts("SELECT category, COUNT(*) c FROM lost_items GROUP BY category ORDER BY c DESC", 3)
    notes = []
    if lost_cat:
        notes.append(f"Most frequently reported lost category: {lost_cat[0][0]} ({lost_cat[0][1]} reports).")
    if loc:
        notes.append(f"Busiest place for lost and found reports: {loc[0][0]} ({loc[0][1]} reports).")
    day = db.get_db().execute("SELECT strftime('%w', event_date) d, COUNT(*) c FROM lost_items GROUP BY d ORDER BY c DESC LIMIT 1").fetchone()
    if day:
        notes.append(f"Items are most often lost on {['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][int(day['d'])]}s.")
    return {"categories": cat, "locations": loc, "notes": notes}


@bp.route("/")
@admin_required
def dashboard():
    lifecycle.maybe_expire()
    thr = ms.threshold()
    stats = {
        "users": n("SELECT COUNT(*) FROM users"), "students": n("SELECT COUNT(*) FROM users WHERE user_type = 'student' AND role = 'user'"),
        "faculty": n("SELECT COUNT(*) FROM users WHERE user_type = 'faculty'"), "staff": n("SELECT COUNT(*) FROM users WHERE user_type = 'staff'"),
        "lost": n("SELECT COUNT(*) FROM lost_items"), "found": n("SELECT COUNT(*) FROM found_items"),
        "matches": n("SELECT COUNT(*) FROM matches WHERE score >= ?", thr),
        "pending": n("SELECT COUNT(*) FROM claims WHERE status = 'pending'"), "approved": n("SELECT COUNT(*) FROM claims WHERE status = 'approved'"),
        "rejected": n("SELECT COUNT(*) FROM claims WHERE status = 'rejected'"),
        "returned": n("SELECT COUNT(*) FROM found_items WHERE status = 'returned'"),
        "disputes": dispute_count(), "flags": n("SELECT COUNT(*) FROM item_flags WHERE status = 'open'"),
        "to_verify": db.pending_report_count(),
    }
    match_stats = {"total": n("SELECT COUNT(*) FROM matches"), "avg": n("SELECT COALESCE(AVG(score), 0) FROM matches"), "with_image": n("SELECT COUNT(*) FROM matches WHERE image_score IS NOT NULL"),
                   "confirmed": n("SELECT COUNT(*) FROM claims WHERE status IN ('approved', 'returned')")}
    pending = db.get_db().execute("SELECT c.id, c.created_at, f.title, u.name FROM claims c JOIN found_items f ON f.id = c.found_id "
                                  "JOIN users u ON u.id = c.user_id WHERE (c.status = 'pending' AND (c.needs_admin = 1 OR ?)) OR (c.status = 'rejected' AND c.disputed = 1) ORDER BY c.id LIMIT 5", (1 if cs.claim_mode() == "admin" else 0,)).fetchall()
    return render_template("admin/dashboard.html", stats=stats, charts=chart_data(), pending=pending, feed=db.community_feed(12), insight=insights(), match_stats=match_stats,
                           activity=recent_activity(8), ai=imaging.status_info())


def dispute_count():
    return n("SELECT COUNT(*) FROM claims WHERE (status = 'pending' AND needs_admin = 1) OR (status = 'rejected' AND disputed = 1)")


def recent_activity(limit=30):
    """Administrator actions and item events together, newest first."""
    conn = db.get_db()
    rows = [("admin", r["created_at"], f"{r['name']}: {r['action']} {r['detail'] or ''}".strip()) for r in conn.execute(
        "SELECT a.*, u.name FROM admin_activity a JOIN users u ON u.id = a.admin_id ORDER BY a.id DESC LIMIT ?", (limit,))]
    rows += [(r["kind"], r["created_at"], f"{r['kind'].capitalize()} #{r['item_id']}: {r['note']}") for r in conn.execute("SELECT * FROM item_status_history ORDER BY id DESC LIMIT ?", (limit,))]
    return sorted(rows, key=lambda r: r[1], reverse=True)[:limit]


@bp.route("/students")
@admin_required
def students():
    utype = request.args.get("type", "")
    rows = db.get_db().execute(
        "SELECT u.*, (SELECT COUNT(*) FROM lost_items WHERE user_id = u.id) AS lost_n, (SELECT COUNT(*) FROM found_items WHERE user_id = u.id) AS found_n "
        "FROM users u " + ("WHERE u.user_type = ? " if utype in USER_TYPES else "") + "ORDER BY u.role DESC, u.id", (utype,) if utype in USER_TYPES else ()).fetchall()
    return render_template("admin/students.html", rows=rows, utype=utype)


@bp.route("/students/<int:uid>/role", methods=["POST"])
@admin_required
def set_role(uid):
    """Give or take administrator permissions. Registration never grants them."""
    conn = db.get_db()
    u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if u is None:
        abort(404)
    if u["id"] == g.user["id"]:
        flash("You cannot change your own role.", "error")
    else:
        new = "user" if u["role"] == "admin" else "admin"
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (new, uid))
        db.admin_log(g.user["id"], "set_role", f"{u['usn']} -> {new}")
        conn.commit()
        flash(f"{u['name']} is now {'an administrator' if new == 'admin' else 'a regular user'}.", "ok")
    return redirect(url_for("admin.students"))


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
    item = conn.execute(f"SELECT title, image FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    its.delete_item_files(kind, item_id)
    conn.execute(f"DELETE FROM {db.TABLE[kind]} WHERE id = ?", (item_id,))
    db.admin_log(g.user["id"], "delete_report", f"{kind} #{item_id} '{item['title']}'")
    conn.commit()
    delete_image(item["image"])
    flash("Report removed.", "ok")
    return redirect(url_for("admin.items", kind=kind))


@bp.route("/items/<kind>/<int:item_id>/hide", methods=["POST"])
@admin_required
def hide_item(kind, item_id):
    """Moderation: hide (or restore) a report without deleting it."""
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT title, hidden, user_id FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    conn.execute(f"UPDATE {db.TABLE[kind]} SET hidden = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (0 if item["hidden"] else 1, item_id))
    db.log_status(kind, item_id, "Report restored by administrator" if item["hidden"] else "Report hidden by administrator")
    if not item["hidden"]:
        db.notify(item["user_id"], f"Your {kind} report '{item['title']}' was hidden by an administrator.", url_for("student.my_reports"), "system")
    db.admin_log(g.user["id"], "restore_report" if item["hidden"] else "hide_report", f"{kind} #{item_id} '{item['title']}'")
    conn.commit()
    flash("Report restored." if item["hidden"] else "Report hidden.", "ok")
    return redirect(url_for("admin.items", kind=kind))


@bp.route("/flags")
@admin_required
def flags():
    rows = db.get_db().execute("SELECT f.*, u.name AS reporter FROM item_flags f JOIN users u ON u.id = f.reporter_id WHERE f.status = 'open' ORDER BY f.id").fetchall()
    out = []
    for r in rows:
        it = db.get_db().execute(f"SELECT id, title, hidden FROM {db.TABLE[r['kind']]} WHERE id = ?", (r["item_id"],)).fetchone()
        out.append((r, it))
    return render_template("admin/flags.html", rows=out)


@bp.route("/flags/<int:flag_id>/<action>", methods=["POST"])
@admin_required
def flag_decide(flag_id, action):
    if action not in ("dismiss", "hide"):
        abort(404)
    conn = db.get_db()
    f = conn.execute("SELECT * FROM item_flags WHERE id = ?", (flag_id,)).fetchone()
    if f is None:
        abort(404)
    if action == "hide":
        conn.execute(f"UPDATE {db.TABLE[f['kind']]} SET hidden = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (f["item_id"],))
        db.log_status(f["kind"], f["item_id"], "Report hidden by administrator after a user report")
    conn.execute("UPDATE item_flags SET status = ?, resolved_at = CURRENT_TIMESTAMP WHERE id = ?", ("actioned" if action == "hide" else "dismissed", flag_id))
    db.admin_log(g.user["id"], f"flag_{action}", f"{f['kind']} #{f['item_id']}")
    conn.commit()
    flash("Report hidden." if action == "hide" else "Flag dismissed.", "ok")
    return redirect(url_for("admin.flags"))


@bp.route("/matches")
@admin_required
def matches():
    rows = db.get_db().execute(
        "SELECT m.*, l.title AS lost_title, lu.name AS lost_user, f.title AS found_title, fu.name AS found_user, f.status AS found_status, l.status AS lost_status, "
        "l.verification AS lost_ver, f.verification AS found_ver "
        "FROM matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id "
        "JOIN users lu ON lu.id = l.user_id JOIN users fu ON fu.id = f.user_id ORDER BY m.score DESC").fetchall()
    return render_template("admin/matches.html", rows=rows, threshold=ms.threshold())


# ---------------------------------------------------------------- report verification (step 1)
@bp.route("/reports")
@admin_required
def reports():
    """Queue of lost/found reports. New reports stay hidden and unmatched until an administrator approves them."""
    kind, status = request.args.get("kind", ""), request.args.get("status", "pending")
    if status not in ("pending", "verified", "rejected"):
        status = "pending"
    rows = []
    for k in (kind,) if kind in db.TABLE else db.TABLE:
        rows += db.get_db().execute(
            f"SELECT i.*, '{k}' AS kind, u.name AS reporter, u.usn AS reporter_usn FROM {db.TABLE[k]} i JOIN users u ON u.id = i.user_id "
            "WHERE i.verification = ? ORDER BY i.id", (status,)).fetchall()
    rows.sort(key=lambda r: r["created_at"])
    return render_template("admin/reports.html", rows=rows, status=status, kind=kind)


@bp.route("/reports/<kind>/<int:item_id>/<action>", methods=["POST"])
@admin_required
def review_report(kind, item_id, action):
    if kind not in db.TABLE or action not in ("approve", "reject"):
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    note = request.form.get("note", "").strip()[:300]
    if item["verification"] != "pending":
        flash(f"This report is already {item['verification']}.", "error")
        return redirect(url_for("admin.reports"))
    if action == "approve":
        conn.execute(f"UPDATE {db.TABLE[kind]} SET verification = 'verified', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (note or None, item_id))
        db.log_status(kind, item_id, "Report verified by administrator")
        db.notify(item["user_id"], f"Your {kind} report '{item['title']}' was verified and is now live. Matching has started.", url_for("student.my_reports"))
        alerts = ms.refresh_matches(kind, item_id)
        msg = f"Report verified and published. {alerts} potential match alert(s) sent." if alerts else "Report verified and published."
    else:
        conn.execute(f"UPDATE {db.TABLE[kind]} SET verification = 'rejected', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (note or None, item_id))
        db.log_status(kind, item_id, "Report rejected by administrator")
        db.notify(item["user_id"], f"Your {kind} report '{item['title']}' was not accepted." + (f" Reason: {note}" if note else "") + " You can edit and resubmit it.", url_for("student.my_reports"))
        msg = "Report rejected; the student was notified."
    db.admin_log(g.user["id"], f"report_{action}", f"{kind} #{item_id} '{item['title']}'")
    conn.commit()
    flash(msg, "ok")
    return redirect(url_for("admin.reports", kind=kind))


# ---------------------------------------------------------------- lost <-> found pair verification (step 2)
def _pair(match_id):
    return db.get_db().execute(
        "SELECT m.*, l.title AS l_title, l.category AS l_cat, l.description AS l_desc, l.location AS l_loc, l.event_date AS l_date, l.image AS l_img, "
        "l.private_details AS l_private, l.status AS l_status, l.verification AS l_ver, l.user_id AS l_uid, lu.name AS l_user, lu.usn AS l_usn, lu.email AS l_email, "
        "f.title AS f_title, f.category AS f_cat, f.description AS f_desc, f.location AS f_loc, f.event_date AS f_date, f.image AS f_img, "
        "f.private_details AS f_private, f.status AS f_status, f.verification AS f_ver, f.user_id AS f_uid, fu.name AS f_user, fu.usn AS f_usn, fu.email AS f_email "
        "FROM matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id "
        "JOIN users lu ON lu.id = l.user_id JOIN users fu ON fu.id = f.user_id WHERE m.id = ?", (match_id,)).fetchone()


@bp.route("/matches/<int:match_id>")
@admin_required
def match_review(match_id):
    m = _pair(match_id)
    if m is None:
        abort(404)
    sim = text_similarity(m["l_private"] or "", m["f_private"] or "") if m["l_private"] and m["f_private"] else None
    open_claim = db.get_db().execute("SELECT id FROM claims WHERE found_id = ? AND user_id = ? AND status = 'pending'", (m["found_id"], m["l_uid"])).fetchone()
    ready = m["l_ver"] == "verified" and m["f_ver"] == "verified" and m["l_status"] == "open" and m["f_status"] == "open" and m["review"] == "new"
    return render_template("admin/match_review.html", m=m, sim=sim, ready=ready, open_claim=open_claim)


@bp.route("/matches/<int:match_id>/<action>", methods=["POST"])
@admin_required
def match_decide(match_id, action):
    if action not in ("confirm", "dismiss"):
        abort(404)
    conn = db.get_db()
    m = _pair(match_id)
    if m is None:
        abort(404)
    if m["review"] != "new" or not (m["l_ver"] == "verified" and m["f_ver"] == "verified" and m["l_status"] == "open" and m["f_status"] == "open"):
        flash("This pair can no longer be reviewed (already decided, or one of the reports is not open and verified).", "error")
        return redirect(url_for("admin.match_review", match_id=match_id))
    note = request.form.get("note", "").strip()[:300]
    if action == "dismiss":
        conn.execute("UPDATE matches SET review = 'dismissed' WHERE id = ?", (match_id,))
        db.log_status("lost", m["lost_id"], "Administrator reviewed a suggested match and dismissed it")
        db.log_status("found", m["found_id"], "Administrator reviewed a suggested match and dismissed it")
        db.admin_log(g.user["id"], "match_dismiss", f"lost #{m['lost_id']} / found #{m['found_id']}")
        conn.commit()
        flash("Pair dismissed: it is no longer suggested to the students.", "ok")
        return redirect(url_for("admin.matches"))
    # confirm: the lost owner becomes the claimant; reuse their own pending claim for this item if they already made one
    claim = conn.execute("SELECT id FROM claims WHERE found_id = ? AND user_id = ? AND status = 'pending' ORDER BY id LIMIT 1", (m["found_id"], m["l_uid"])).fetchone()
    if claim:
        claim_id = claim["id"]
        conn.execute("UPDATE claims SET lost_id = ? WHERE id = ?", (m["lost_id"], claim_id))
    else:
        proof = m["l_private"] or "(no private details recorded; verified by administrator)"
        claim_id = conn.execute(
            "INSERT INTO claims (found_id, lost_id, user_id, explanation, proof, proof_similarity, status) VALUES (?,?,?,?,?,?,'pending')",
            (m["found_id"], m["lost_id"], m["l_uid"], "Lost and found reports were matched and verified by the administrator.", proof,
             text_similarity(proof, m["f_private"] or ""))).lastrowid
    cs.approve(conn, claim_id, m["found_id"], m["lost_id"], m["l_uid"], m["f_uid"], m["f_title"], note, "admin")
    conn.execute("UPDATE matches SET review = 'confirmed' WHERE id = ?", (match_id,))
    db.admin_log(g.user["id"], "match_confirm", f"lost #{m['lost_id']} + found #{m['found_id']} -> claim #{claim_id}")
    conn.commit()
    flash("Pair verified. Both students were notified; mark the claim as returned after handover.", "ok")
    return redirect(url_for("admin.verify", claim_id=claim_id))


@bp.route("/claims")
@admin_required
def claims():
    status = request.args.get("status", "")
    sql = ("SELECT c.id, c.status, c.created_at, c.needs_admin, c.flag_reason, c.disputed, f.title, u.name AS claimant FROM claims c JOIN found_items f ON f.id = c.found_id "
           "JOIN users u ON u.id = c.user_id")
    if status == "review":      # disputed, suspicious, conflicting or valuable-item claims
        rows = db.get_db().execute(sql + " WHERE (c.status = 'pending' AND c.needs_admin = 1) OR (c.status = 'rejected' AND c.disputed = 1) ORDER BY c.id DESC").fetchall()
    else:
        rows = db.get_db().execute(sql + (" WHERE c.status = ?" if status else "") + " ORDER BY c.id DESC", (status,) if status else ()).fetchall()
    return render_template("admin/claims.html", rows=rows, status=status)


@bp.route("/claims/<int:claim_id>")
@admin_required
def verify(claim_id):
    c = db.get_db().execute(
        "SELECT c.*, f.title AS found_title, f.description AS found_desc, f.private_details AS found_private, f.location AS found_location, "
        "f.event_date AS found_date, f.user_id AS finder_id, fu.name AS finder, u.name AS claimant, u.usn AS claimant_usn, u.email AS claimant_email, "
        "l.title AS lost_title, l.description AS lost_desc, l.private_details AS lost_private, l.location AS lost_location, l.event_date AS lost_date, "
        "l.user_id AS lost_uid FROM claims c JOIN found_items f ON f.id = c.found_id JOIN users fu ON fu.id = f.user_id "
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
        cs.approve(conn, claim_id, c["found_id"], c["lost_id"], c["user_id"], c["finder_id"], c["title"], note, "admin")
    elif action == "reject":
        conn.execute("UPDATE claims SET status = 'rejected', admin_note = ?, reviewed_at = CURRENT_TIMESTAMP, decided_by = 'admin', needs_admin = 0 WHERE id = ?", (note, claim_id))
        db.log_status("found", c["found_id"], "Claim rejected by administrator")
        db.notify(c["user_id"], f"{mine.capitalize()} was rejected." + (f" Note: {note}" if note else ""), link)
    else:
        cs.complete(conn, claim_id, "admin")
    db.admin_log(g.user["id"], f"claim_{action}", f"claim #{claim_id} for '{c['title']}'")
    conn.commit()
    flash(f"Claim {'approved' if action == 'approve' else 'rejected' if action == 'reject' else 'marked as returned'}.", "ok")
    return redirect(url_for("admin.claims"))


@bp.route("/claims/<int:claim_id>/resolve/<action>", methods=["POST"])
@admin_required
def resolve_dispute(claim_id, action):
    """Disputed rejection: overturn it (approve, which opens the handover) or uphold the finder's decision."""
    if action not in ("overturn", "uphold"):
        abort(404)
    conn = db.get_db()
    c = conn.execute("SELECT c.*, f.title, f.status AS found_status, f.user_id AS finder_id FROM claims c JOIN found_items f ON f.id = c.found_id WHERE c.id = ?", (claim_id,)).fetchone()
    if c is None:
        abort(404)
    note = request.form.get("note", "").strip()[:300]
    if c["status"] != "rejected" or not c["disputed"]:
        flash("This claim has no open dispute.", "error")
    elif action == "overturn" and c["found_status"] != "open":
        flash("The item is no longer open, so the decision cannot be overturned.", "error")
    elif action == "overturn":
        cs.approve(conn, claim_id, c["found_id"], c["lost_id"], c["user_id"], c["finder_id"], c["title"], note, "admin")
        conn.execute("UPDATE claims SET resolution_note = ? WHERE id = ?", (note, claim_id))
        db.admin_log(g.user["id"], "dispute_overturn", f"claim #{claim_id}")
        conn.commit()
        flash("Dispute resolved: claim approved and the handover is open.", "ok")
    else:
        conn.execute("UPDATE claims SET disputed = 0, resolution_note = ? WHERE id = ?", (note or "Decision upheld by administrator.", claim_id))
        db.notify(c["user_id"], f"An administrator reviewed your dispute for '{c['title']}' and upheld the decision." + (f" Note: {note}" if note else ""), url_for("handover.claim_view", claim_id=claim_id), "claim")
        db.admin_log(g.user["id"], "dispute_uphold", f"claim #{claim_id}")
        conn.commit()
        flash("Dispute resolved: the original decision stands.", "ok")
    return redirect(url_for("admin.verify", claim_id=claim_id))


@bp.route("/activity")
@admin_required
def activity():
    return render_template("admin/activity.html", rows=recent_activity(120))


EXPORTS = {
    "summary": ("metric,value", lambda c: [("users", n("SELECT COUNT(*) FROM users")), ("lost_reports", n("SELECT COUNT(*) FROM lost_items")), ("found_reports", n("SELECT COUNT(*) FROM found_items")),
                                           ("matches", n("SELECT COUNT(*) FROM matches")), ("returned_items", n("SELECT COUNT(*) FROM found_items WHERE status = 'returned'")),
                                           ("disputed_claims", dispute_count())]),
    "categories": ("category,reports", lambda c: [tuple(r) for r in c.execute("SELECT category, COUNT(*) FROM (SELECT category FROM lost_items UNION ALL SELECT category FROM found_items) GROUP BY category ORDER BY 2 DESC")]),
    "locations": ("location,reports", lambda c: [tuple(r) for r in c.execute("SELECT COALESCE(NULLIF(building, ''), NULLIF(location_type, ''), location), COUNT(*) FROM (SELECT building, location_type, location FROM lost_items UNION ALL SELECT building, location_type, location FROM found_items) GROUP BY 1 ORDER BY 2 DESC")]),
    "reports": ("kind,id,title,category,location,event_date,reported_at_utc,status", lambda c: [tuple(r) for k, t in db.TABLE.items() for r in c.execute(f"SELECT '{k}', id, title, category, location, event_date, created_at, status FROM {t} ORDER BY id")]),
}


@bp.route("/export/<name>.csv")
@admin_required
def export_csv(name):
    """CSV statistics. Private details, proofs, e-mails and messages are never exported."""
    if name not in EXPORTS:
        abort(404)
    header, rows = EXPORTS[name]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header.split(","))
    w.writerows(rows(db.get_db()))
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=campusfind_{name}.csv"})


@bp.route("/analytics")
@admin_required
def analytics():
    return render_template("admin/analytics.html", charts=chart_data(), insight=insights(), exports=list(EXPORTS))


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
            days = int(request.form.get("expiry_days", "60") or 0)
            if not 0 <= days <= 3650:
                raise ValueError
        except ValueError:
            flash("Alert threshold must be a whole number between 10 and 90, and expiry days between 0 and 3650.", "error")
            return redirect(url_for("admin.settings"))
        tzname = request.form.get("timezone", "Asia/Kolkata").strip() or "Asia/Kolkata"
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(tzname)
        except Exception:
            if tzname not in ("Asia/Kolkata", "UTC"):
                flash("Unknown timezone name (example: Asia/Kolkata).", "error")
                return redirect(url_for("admin.settings"))
        db.set_setting("alert_threshold", f"{pct / 100:.2f}")
        db.set_setting("registration_open", "1" if request.form.get("registration_open") else "0")
        db.set_setting("admin_contact", request.form.get("admin_contact", "").strip()[:300])
        db.set_setting("require_report_verification", "1" if request.form.get("require_report_verification") else "0")
        db.set_setting("claim_mode", "admin" if request.form.get("claim_mode") == "admin" else "peer")
        db.set_setting("expiry_days", str(days))
        db.set_setting("timezone", tzname)
        db.set_setting("review_categories", request.form.get("review_categories", "").strip()[:200])
        db.set_setting("email_domain", request.form.get("email_domain", "").strip().lstrip("@")[:100])
        db.admin_log(g.user["id"], "update_settings", f"threshold {pct}%, expiry {days} days")
        conn.commit()
        flash("Settings saved.", "ok")
        return redirect(url_for("admin.settings"))
    import os
    activity = conn.execute("SELECT a.*, u.name FROM admin_activity a JOIN users u ON u.id = a.admin_id ORDER BY a.id DESC LIMIT 30").fetchall()
    cfg = {k: db.get_setting(k, v) for k, v in db.DEFAULT_SETTINGS.items()}
    return render_template("admin/settings.html", threshold=round(ms.threshold() * 100), reg=cfg["registration_open"] == "1", contact=cfg["admin_contact"], cfg=cfg,
                           activity=activity, api_on=bool(os.environ.get("ANTHROPIC_API_KEY")), ai=imaging.status_info(), locations=LOCATION_TYPES)


@bp.route("/settings/expire-now", methods=["POST"])
@admin_required
def expire_now():
    k = lifecycle.expire_old_reports()
    db.admin_log(g.user["id"], "expire_reports", f"{k} reports made inactive")
    db.get_db().commit()
    flash(f"{k} old report(s) were made inactive." if k else "No reports are old enough to expire.", "ok")
    return redirect(url_for("admin.settings"))
