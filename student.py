"""Pages for students, faculty and staff: dashboard, reporting, browsing, matches, claims, notifications."""
import timeutil
from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

import claims_service as cs
import db
from names import first_name
import imaging
import items_service as its
import lifecycle
import matching_service as ms
import status as st
from helpers import CATEGORIES, MAX_PHOTOS, delete_image, login_required, save_images, validate_report
from matcher import text_similarity

bp = Blueprint("student", __name__)


def count(sql, *args):
    return db.get_db().execute(sql, args).fetchone()[0]


def tzname():
    return db.get_setting("timezone", timeutil.DEFAULT_TZ)


def today_local():
    from datetime import datetime
    return datetime.now(timeutil.get_tz(tzname())).date().isoformat()


def _visible(item):
    """Unverified, rejected or hidden reports are visible only to their owner and administrators."""
    mine = g.user is not None and (g.user["id"] == item["user_id"] or g.user["role"] == "admin")
    if item["hidden"] and not mine:
        return False
    return item["verification"] == "verified" or mine


def _item(kind, item_id):
    """One report with its reporter, derived status and public-safe data (private_details is only added by the owner/admin pages)."""
    thr = db.get_setting("alert_threshold", "0.30")
    row = db.get_db().execute(f"SELECT i.*, u.name AS reporter, {st.state_cols(kind, 'i', thr)} FROM {db.TABLE[kind]} i JOIN users u ON u.id = i.user_id WHERE i.id = ?", (item_id,)).fetchone()
    if row is None:
        return None, None
    d = dict(row)
    d["kind"] = kind
    d["state"] = st.display_status(kind, d)
    d["state_css"] = st.STATE_CSS[d["state"]]
    return row, d


# ------------------------------------------------------------------ dashboard
@bp.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))
    lifecycle.maybe_expire()
    uid, conn = g.user["id"], db.get_db()
    mine = ms.matches_for_user(uid, ms.threshold())
    stats = {
        "lost": count("SELECT COUNT(*) FROM lost_items WHERE verification = 'verified' AND hidden = 0"),
        "found": count("SELECT COUNT(*) FROM found_items WHERE verification = 'verified' AND hidden = 0"),
        "matches": len(mine),
        "returned": count("SELECT (SELECT COUNT(*) FROM found_items WHERE status = 'returned') + (SELECT COUNT(*) FROM lost_items WHERE outcome = 'recovered')"),
        "active": count("SELECT (SELECT COUNT(*) FROM lost_items WHERE user_id = ? AND status = 'open' AND is_active = 1) + (SELECT COUNT(*) FROM found_items WHERE user_id = ? AND status = 'open' AND is_active = 1)", uid, uid),
        "pending": count("SELECT COUNT(*) FROM claims WHERE user_id = ? AND status = 'pending'", uid),
        "my_returned": count("SELECT (SELECT COUNT(*) FROM lost_items WHERE user_id = ? AND status = 'returned') + (SELECT COUNT(*) FROM found_items WHERE user_id = ? AND status = 'returned')", uid, uid),
        "unread_msgs": count("SELECT COUNT(*) FROM messages m JOIN conversations c ON c.id = m.conversation_id WHERE m.read_at IS NULL AND m.sender_id != ? AND (c.owner_id = ? OR c.finder_id = ?)", uid, uid, uid),
    }
    notes = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    feed = db.community_feed(16)
    return render_template("student/dashboard.html", stats=stats, matches=mine[:3], notes=notes, feed=feed, photos=[r for r in feed if r["image"]][:8])


# ------------------------------------------------------------------ reporting
def _report_form_context(kind, form, **extra):
    return dict(kind=kind, form=form, today=today_local(), ai=imaging.status_info(), max_photos=MAX_PHOTOS, **extra)


@bp.route("/report/<kind>", methods=["GET", "POST"])
@login_required
def report(kind):
    if kind not in db.TABLE:
        abort(404)
    dups = []
    if request.method == "POST":
        clean, errors = validate_report(request.form, tzname())
        if not errors and not request.form.get("confirm_duplicate"):
            dups = ms.find_duplicates(kind, g.user["id"], clean)
            if dups:
                flash("This looks very similar to an existing report. Check the list below; if yours is different, press 'Submit anyway'. (Please choose your photos again.)", "error")
        if not errors and not dups:
            try:
                names = save_images(request.files.getlist("images") + request.files.getlist("image"))
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for e in errors:
                flash(e, "error")
        elif not dups:
            conn = db.get_db()
            verification = its.verification_for_new_report()
            item_id = its.create_item(kind, g.user["id"], clean, verification)
            its.attach_images(kind, item_id, names)
            alerts = 0
            if verification == "verified":
                db.log_status(kind, item_id, f"{kind.capitalize()} report submitted by {g.user['name']}")
                alerts = ms.refresh_matches(kind, item_id)
                msg = "Report submitted. CampusFind is now looking for matches" + (f" and found {alerts} possible match(es); both owners were notified." if alerts else ": you will be notified automatically when one appears.")
            else:
                db.log_status(kind, item_id, f"Reported as {kind} by {g.user['name']} (waiting for administrator verification)")
                db.notify_admins(f"New {kind} report '{clean['title']}' by {g.user['name']} is waiting for verification.", url_for("admin.reports", kind=kind))
                msg = f"Report submitted. An administrator will verify your {kind} item; it goes live and is matched once approved."
            conn.commit()
            flash(msg, "ok")
            return redirect(url_for("student.my_reports"))
    return render_template("student/report.html", **_report_form_context(kind, request.form, dups=dups))


@bp.route("/my-reports")
@login_required
def my_reports():
    conn, thr, out = db.get_db(), db.get_setting("alert_threshold", "0.30"), {}
    for kind, tbl in db.TABLE.items():
        rows = conn.execute(f"SELECT i.*, {st.state_cols(kind, 'i', thr)} FROM {tbl} i WHERE i.user_id = ? ORDER BY i.id DESC", (g.user["id"],)).fetchall()
        out[kind] = st.annotate(kind, rows)
    return render_template("student/my_reports.html", lost=out["lost"], found=out["found"])


@bp.route("/report-detail/<kind>/<int:item_id>")
@login_required
def report_detail(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    row, item = _item(kind, item_id)
    if row is None or (row["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        abort(404)      # other students cannot even tell the report exists, so private details cannot leak
    col = "lost_id" if kind == "lost" else "found_id"
    matches = [m for m in ms.matches_for_user(row["user_id"]) if m[col] == item_id]
    claims = db.get_db().execute("SELECT c.id, c.status, c.created_at, u.name AS claimant FROM claims c JOIN users u ON u.id = c.user_id WHERE " + ("c.found_id" if kind == "found" else "c.lost_id") + " = ? ORDER BY c.id DESC", (item_id,)).fetchall()
    return render_template("student/report_detail.html", kind=kind, item=item, matches=matches, history=db.history_of(kind, item_id), images=db.images_of(kind, item_id), claims=claims)


@bp.route("/my-reports/<kind>/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_report(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ? AND user_id = ?", (item_id, g.user["id"])).fetchone()
    if item is None:
        abort(404)
    if item["status"] != "open":
        flash("Only open reports can be edited.", "error")
        return redirect(url_for("student.report_detail", kind=kind, item_id=item_id))
    images = db.images_of(kind, item_id)
    if request.method == "POST":
        clean, errors = validate_report(request.form, tzname())
        names = []
        remove_ids = {int(x) for x in request.form.getlist("remove_img") if x.isdigit()}
        if request.form.get("remove_image") == "1":
            remove_ids = {r["id"] for r in images}
        if not errors:
            try:
                names = save_images(request.files.getlist("images") + request.files.getlist("image"))
                if len(images) - len(remove_ids & {r["id"] for r in images}) + len(names) > MAX_PHOTOS:
                    for n in names:
                        delete_image(n)
                    names = []
                    raise ValueError(f"A report can have up to {MAX_PHOTOS} photos in total.")
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            conn.execute(f"UPDATE {db.TABLE[kind]} SET title=?, category=?, description=?, event_date=?, event_time=?, location=?, location_type=?, building=?, floor=?, room=?, "
                         "color=?, brand=?, is_valuable=?, private_details=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (clean["title"], clean["category"], clean["description"], clean["event_date"], clean["event_time"], clean["location"], clean["location_type"], clean["building"],
                          clean["floor"], clean["room"], clean["color"], clean["brand"], clean["is_valuable"], clean["private_details"], item_id))
            if remove_ids:
                its.remove_images(kind, item_id, remove_ids)
            if names:
                its.attach_images(kind, item_id, names)
            col = "lost_id" if kind == "lost" else "found_id"
            conn.execute(f"DELETE FROM matches WHERE {col} = ?", (item_id,))      # details changed: recompute the AI matches
            db.log_status(kind, item_id, f"Report edited by {g.user['name']}")
            resubmitted = item["verification"] == "rejected"
            if resubmitted:      # a corrected rejected report goes back to the administrator
                conn.execute(f"UPDATE {db.TABLE[kind]} SET verification = 'pending', admin_note = NULL, reviewed_at = NULL WHERE id = ?", (item_id,))
                db.log_status(kind, item_id, "Resubmitted for administrator verification")
                db.notify_admins(f"{kind.capitalize()} report '{clean['title']}' was corrected and resubmitted by {g.user['name']}.", url_for("admin.reports", kind=kind))
            alerts = ms.refresh_matches(kind, item_id)      # no-op until the report is verified
            conn.commit()
            flash("Report updated." + (" It was sent back for administrator verification." if resubmitted else "") + (f" {alerts} potential match alert(s) were sent." if alerts else ""), "ok")
            return redirect(url_for("student.report_detail", kind=kind, item_id=item_id))
        form = request.form
    else:
        form = dict(item)
    return render_template("student/report.html", **_report_form_context(kind, form, editing=item, images=images, dups=[]))


@bp.route("/my-reports/lost/<int:item_id>/recovered", methods=["POST"])
@login_required
def mark_recovered(item_id):
    """The owner got a lost item back (or found it themselves): close the report as RECOVERED."""
    conn = db.get_db()
    item = conn.execute("SELECT * FROM lost_items WHERE id = ? AND user_id = ?", (item_id, g.user["id"])).fetchone()
    if item is None:
        abort(404)
    if item["status"] != "open":
        flash("Only open reports can be closed.", "error")
    else:
        conn.execute("UPDATE lost_items SET status = 'returned', outcome = 'recovered', returned_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (item_id,))
        db.log_status("lost", item_id, f"Marked as recovered by {g.user['name']}")
        conn.commit()
        flash("Great news! Your lost report has been closed as recovered.", "ok")
    return redirect(url_for("student.my_reports"))


@bp.route("/my-reports/<kind>/<int:item_id>/renew", methods=["POST"])
@login_required
def renew(kind, item_id):
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ? AND user_id = ?", (item_id, g.user["id"])).fetchone()
    if item is None:
        abort(404)
    if item["is_active"] or item["status"] != "open":
        flash("This report is already active.", "error")
    else:
        conn.execute(f"UPDATE {db.TABLE[kind]} SET is_active = 1, outcome = NULL, closed_at = NULL, renewed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (item_id,))
        db.log_status(kind, item_id, f"Report renewed by {g.user['name']}")
        ms.refresh_matches(kind, item_id)
        conn.commit()
        flash("Report renewed and active again.", "ok")
    return redirect(url_for("student.report_detail", kind=kind, item_id=item_id))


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
        its.delete_item_files(kind, item_id)
        conn.execute(f"DELETE FROM {db.TABLE[kind]} WHERE id = ?", (item_id,))
        conn.commit()
        delete_image(item["image"])
        flash("Report withdrawn.", "ok")
    return redirect(url_for("student.my_reports"))


@bp.route("/report-item/<kind>/<int:item_id>/flag", methods=["POST"])
@login_required
def flag_item(kind, item_id):
    """Anyone can report an inappropriate or misleading report to the administrators."""
    if kind not in db.TABLE:
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    reason = request.form.get("reason", "").strip()[:300]
    if item is None or not _visible(item):
        abort(404)
    if len(reason) < 5:
        flash("Please say briefly what is wrong with this report.", "error")
    elif conn.execute("SELECT 1 FROM item_flags WHERE kind = ? AND item_id = ? AND reporter_id = ? AND status = 'open'", (kind, item_id, g.user["id"])).fetchone():
        flash("You have already reported this item; an administrator will review it.", "ok")
    else:
        conn.execute("INSERT INTO item_flags (kind, item_id, reporter_id, reason) VALUES (?,?,?,?)", (kind, item_id, g.user["id"], reason))
        db.notify_admins(f"A {kind} report '{item['title']}' was reported as inappropriate.", url_for("admin.flags"))
        conn.commit()
        flash("Thank you. An administrator will review this report.", "ok")
    return redirect(request.referrer or url_for("student.browse"))


# ------------------------------------------------------------------ browsing and detail pages
@bp.route("/browse")
def browse():
    lifecycle.maybe_expire()
    a = request.args
    kind = a.get("type", "found")
    if kind not in db.TABLE:
        kind = "found"
    if kind == "lost" and g.user is None:
        flash("Please log in to see lost items.", "error")
        return redirect(url_for("auth.login"))
    thr = db.get_setting("alert_threshold", "0.30")
    sql, params = (f"SELECT i.*, u.name AS reporter, '{kind}' AS kind, (i.created_at >= datetime('now', '-1 day')) AS is_new, {st.state_cols(kind, 'i', thr)} "
                   f"FROM {db.TABLE[kind]} i JOIN users u ON u.id = i.user_id WHERE i.verification = 'verified' AND i.hidden = 0 AND i.is_active = 1"), []
    status = a.get("status", "open")
    if a.get("q", "").strip():
        sql += " AND (i.title LIKE ? OR i.description LIKE ? OR i.location LIKE ? OR i.brand LIKE ? OR i.color LIKE ?)"
        params += [f"%{a['q'].strip()}%"] * 5
    if a.get("category") in CATEGORIES:
        sql += " AND i.category = ?"; params.append(a["category"])
    if a.get("location", "").strip():
        sql += " AND (i.location LIKE ? OR i.building LIKE ? OR i.room LIKE ?)"; params += [f"%{a['location'].strip()}%"] * 3
    from campus import BUILDINGS, LOCATION_TYPES
    if a.get("location_type") in LOCATION_TYPES:
        sql += " AND i.location_type = ?"; params.append(a["location_type"])
    if a.get("building") in BUILDINGS:
        sql += " AND i.building = ?"; params.append(a["building"])
    if a.get("date_from"):
        sql += " AND i.event_date >= ?"; params.append(a["date_from"])
    if a.get("date_to"):
        sql += " AND i.event_date <= ?"; params.append(a["date_to"])
    if status in ("open", "claimed", "returned"):
        sql += " AND i.status = ?"; params.append(status)
    rows = db.get_db().execute(sql + " ORDER BY i.event_date DESC, i.id DESC", params).fetchall()   # private_details is never rendered
    return render_template("browse.html", items=st.annotate(kind, rows), a=a, status=status, kind=kind)


@bp.route("/lost/<int:item_id>")
@login_required
def lost_detail(item_id):
    row, item = _item("lost", item_id)
    if row is None or not _visible(row):
        abort(404)
    return render_template("lost_detail.html", item=item, history=db.history_of("lost", item_id), images=db.images_of("lost", item_id), convo=_existing_convo("lost", item))     # private_details is never rendered here


@bp.route("/lost/<int:item_id>/i-found-it", methods=["POST"])
@login_required
def i_found_it(item_id):
    """A student who has seen someone's lost item tells the owner; the owner is notified (no contact details are shared)."""
    conn = db.get_db()
    item = conn.execute("SELECT * FROM lost_items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if item["user_id"] == g.user["id"]:
        flash("This is your own report.", "error")
    elif item["status"] != "open" or item["verification"] != "verified" or not item["is_active"]:
        flash("This item is no longer marked as lost.", "error")
    else:
        msg = f"{g.user['name']} says they may have found your lost '{item['title']}'. Check Browse Items, or report/contact the administrator."
        if conn.execute("SELECT 1 FROM notifications WHERE user_id = ? AND message = ? AND is_read = 0", (item["user_id"], msg)).fetchone():
            flash("The owner has already been notified.", "ok")
        else:
            db.notify(item["user_id"], msg, url_for("student.my_reports"), "match")
            db.log_status("lost", item_id, f"{g.user['name']} reported seeing this item")
            conn.commit()
            flash("The owner has been notified. Please also report it as a found item so it can be matched.", "ok")
    return redirect(url_for("student.lost_detail", item_id=item_id))


def _existing_convo(kind, item):
    """The current user's existing conversation about this report, if any."""
    if g.user is None:
        return None
    col = "found_id" if kind == "found" else "lost_id"
    return db.get_db().execute(f"SELECT id, status FROM conversations WHERE {col} = ? AND (owner_id = ? OR finder_id = ?) ORDER BY id DESC LIMIT 1", (item["id"], g.user["id"], g.user["id"])).fetchone()


@bp.route("/found/<int:item_id>")
def found_detail(item_id):
    row, item = _item("found", item_id)
    if row is None or not _visible(row):
        abort(404)
    my_lost, my_claim = [], None
    if g.user:
        my_lost = db.get_db().execute("SELECT id, title FROM lost_items WHERE user_id = ? AND status = 'open' AND verification = 'verified' AND category = ?", (g.user["id"], row["category"])).fetchall()
        my_claim = db.get_db().execute("SELECT * FROM claims WHERE found_id = ? AND user_id = ? ORDER BY id DESC", (item_id, g.user["id"])).fetchone()
    return render_template("found_detail.html", item=item, my_lost=my_lost, my_claim=my_claim, history=db.history_of("found", item_id),
                           images=db.images_of("found", item_id), convo=_existing_convo("found", item))


# ------------------------------------------------------------------ matches
@bp.route("/matches")
@login_required
def matches():
    return render_template("student/matches.html", matches=ms.matches_for_user(g.user["id"]), threshold=ms.threshold(), ai=imaging.status_info())


@bp.route("/match/<int:match_id>")
@login_required
def match_detail(match_id):
    """Both people see the same similarity breakdown. Private details and contact information are never shown here."""
    m = db.get_db().execute(ms.MATCH_SELECT + "WHERE m.id = ?", (match_id,)).fetchone()
    if m is None or (g.user["id"] not in (m["lost_user"], m["found_user"]) and g.user["role"] != "admin"):
        abort(404)
    is_owner = g.user["id"] == m["lost_user"]
    other_id = m["found_user"] if is_owner else m["lost_user"]
    other = db.get_db().execute("SELECT name FROM users WHERE id = ?", (other_id,)).fetchone()
    convo = db.get_db().execute("SELECT id, status FROM conversations WHERE owner_id = ? AND finder_id = ? AND (found_id = ? OR lost_id = ?) ORDER BY id DESC LIMIT 1",
                                (m["lost_user"], m["found_user"], m["found_id"], m["lost_id"])).fetchone()
    claim = db.get_db().execute("SELECT * FROM claims WHERE found_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1", (m["found_id"], m["lost_user"])).fetchone()
    return render_template("student/match_detail.html", m=m, is_owner=is_owner, other_first=(first_name(other["name"]) if other else "the other person"), convo=convo, claim=claim,
                           lost_images=db.images_of("lost", m["lost_id"]), found_images=db.images_of("found", m["found_id"]), ai=imaging.status_info())


# ------------------------------------------------------------------ claims (the finder reviews; see handover.py)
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
    if item["status"] != "open" or item["verification"] != "verified" or not item["is_active"] or item["hidden"]:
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
        return redirect(url_for("student.found_detail", item_id=item_id))
    sim = text_similarity(proof, item["private_details"] or "")      # advisory only; shown to administrators, never to the claimant
    reason = cs.flag_reason(conn, item, g.user["id"])
    admin_mode = cs.claim_mode() == "admin"
    cid = conn.execute("INSERT INTO claims (found_id, lost_id, user_id, explanation, proof, proof_similarity, needs_admin, flag_reason) VALUES (?,?,?,?,?,?,?,?)",
                       (item_id, lost["id"] if lost else None, g.user["id"], explanation, proof, sim, 1 if (reason and not admin_mode) else 0, reason)).lastrowid
    if reason and not admin_mode:
        cs.flag_claims_for_found(conn, item_id, reason)
    db.log_status("found", item_id, f"Claim submitted by {g.user['name']}")
    if lost:
        db.log_status("lost", lost["id"], "Claim submitted for a possible match")
    if admin_mode or reason:
        db.notify(item["user_id"], f"Someone submitted a claim for the found item '{item['title']}'. An administrator will verify it.", url_for("handover.claim_view", claim_id=cid), "claim")
        db.notify_admins(f"New claim by {g.user['name']} for '{item['title']}' is waiting for verification." + (f" Reason: {reason}" if reason and not admin_mode else ""), url_for("admin.verify", claim_id=cid), "claim")
        msg = "Claim submitted. An administrator will verify it; you will be notified."
    else:
        db.notify(item["user_id"], f"Someone submitted a claim for the found item '{item['title']}'. Review it securely in CampusFind.", url_for("handover.claim_view", claim_id=cid), "claim")
        msg = "Claim submitted. The finder has been notified and will review your proof; you will be notified."
    conn.commit()
    flash(msg, "ok")
    return redirect(url_for("student.found_detail", item_id=item_id))


@bp.route("/my-claims")
@login_required
def my_claims():
    rows = db.get_db().execute("SELECT c.id, c.status, c.created_at, c.reviewed_at, c.admin_note, c.needs_admin, c.disputed, c.returned_at, f.title, f.id AS found_id, h.status AS handover_status "
                               "FROM claims c JOIN found_items f ON f.id = c.found_id LEFT JOIN handovers h ON h.claim_id = c.id WHERE c.user_id = ? ORDER BY c.id DESC", (g.user["id"],)).fetchall()
    to_review = db.get_db().execute("SELECT c.id, c.status, c.created_at, c.needs_admin, f.title FROM claims c JOIN found_items f ON f.id = c.found_id WHERE f.user_id = ? ORDER BY c.id DESC", (g.user["id"],)).fetchall()
    return render_template("student/my_claims.html", claims=rows, to_review=to_review)


# ------------------------------------------------------------------ notifications
@bp.route("/notifications", methods=["GET", "POST"])
@login_required
def notifications():
    conn = db.get_db()
    if request.method == "POST":
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
        conn.commit()
        return redirect(url_for("student.notifications"))
    only = request.args.get("filter", "all")
    rows = conn.execute("SELECT * FROM notifications WHERE user_id = ?" + (" AND is_read = 0" if only == "unread" else "") + " ORDER BY id DESC LIMIT 100", (g.user["id"],)).fetchall()
    return render_template("student/notifications.html", rows=rows, only=only)


@bp.route("/notifications/<int:note_id>/read", methods=["POST"])
@login_required
def notification_read(note_id):
    db.get_db().execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?", (note_id, g.user["id"]))
    db.get_db().commit()
    return redirect(request.referrer or url_for("student.notifications"))


@bp.route("/notifications/<int:note_id>/open")
@login_required
def notification_open(note_id):
    """Marks the notification as read, then goes to the page it points to."""
    n = db.get_db().execute("SELECT * FROM notifications WHERE id = ? AND user_id = ?", (note_id, g.user["id"])).fetchone()
    if n is None:
        abort(404)
    db.get_db().execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (note_id,))
    db.get_db().commit()
    link = n["link"] or ""
    return redirect(link if link.startswith("/") and not link.startswith("//") else url_for("student.notifications"))


@bp.route("/chatbot")
def chatbot_page():
    return render_template("student/chatbot.html")
