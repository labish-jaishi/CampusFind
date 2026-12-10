"""Claim review by the finder and the one-time handover (code + QR) that finishes with the item marked RETURNED.

Privacy: the claimant's proof is shown only to the finder (and administrators); the finder's private details only to the finder.
The advisory proof-similarity number is for administrators only. Everyone else gets a 404.
"""
import re

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import claims_service as cs
import db
from helpers import login_required

try:
    import segno
except ImportError:      # the QR code is optional: the 6-character code always works
    segno = None

bp = Blueprint("handover", __name__)
MAX_CODE_TRIES = 5


def _claim(claim_id):
    c = db.get_db().execute(
        "SELECT c.*, f.title AS found_title, f.description AS found_description, f.category AS found_category, f.location AS found_location, f.event_date AS found_date, "
        "f.private_details AS finder_private, f.user_id AS finder_id, f.is_valuable AS found_valuable, f.image AS found_image, u.name AS claimant, u.department AS claimant_dept, "
        "fu.name AS finder FROM claims c JOIN found_items f ON f.id = c.found_id JOIN users u ON u.id = c.user_id JOIN users fu ON fu.id = f.user_id WHERE c.id = ?", (claim_id,)).fetchone()
    if c is None:
        abort(404)
    return c


def _role(c):
    if g.user["role"] == "admin":
        return "admin"
    if g.user["id"] == c["user_id"]:
        return "owner"
    if g.user["id"] == c["finder_id"]:
        return "finder"
    abort(404)        # unrelated users cannot tell the claim exists


@bp.route("/claims/<int:claim_id>")
@login_required
def claim_view(claim_id):
    c = _claim(claim_id)
    role = _role(c)
    if role == "admin":
        return redirect(url_for("admin.verify", claim_id=claim_id))
    admin_mode = cs.claim_mode() == "admin"
    can_decide = role == "finder" and c["status"] == "pending" and not c["needs_admin"] and not admin_mode
    can_dispute = role == "owner" and c["status"] == "rejected" and c["decided_by"] == "finder" and not c["disputed"]
    h = db.get_db().execute("SELECT id, status FROM handovers WHERE claim_id = ?", (claim_id,)).fetchone()
    return render_template("claims/claim.html", c=c, role=role, can_decide=can_decide, can_dispute=can_dispute, handover=h, admin_mode=admin_mode)


@bp.route("/claims/<int:claim_id>/decide/<action>", methods=["POST"])
@login_required
def decide(claim_id, action):
    c, conn = _claim(claim_id), db.get_db()
    if action not in ("accept", "reject") or _role(c) != "finder":
        abort(404)
    note = request.form.get("note", "").strip()[:300]
    if c["status"] != "pending":
        flash(f"This claim is already {c['status']}.", "error")
    elif c["needs_admin"] or cs.claim_mode() == "admin":
        flash("An administrator must review this claim.", "error")
    elif action == "accept":
        cs.approve(conn, claim_id, c["found_id"], c["lost_id"], c["user_id"], c["finder_id"], c["found_title"], note or None, "finder")
        conn.commit()
        flash("Claim accepted. Meet the owner and confirm the handover on this page.", "ok")
        return redirect(url_for("handover.view", claim_id=claim_id))
    else:
        conn.execute("UPDATE claims SET status = 'rejected', finder_note = ?, decided_by = 'finder', finder_decision_at = CURRENT_TIMESTAMP, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?", (note or None, claim_id))
        db.log_status("found", c["found_id"], "Claim not accepted by the finder")
        db.notify(c["user_id"], f"Your claim for '{c['found_title']}' was not accepted by the finder." + (f" Reason: {note}" if note else "") + " If you are sure the item is yours you can ask an administrator to review it.",
                  url_for("handover.claim_view", claim_id=claim_id), "claim")
        conn.commit()
        flash("Claim declined. The claimant was notified.", "ok")
    return redirect(url_for("handover.claim_view", claim_id=claim_id))


@bp.route("/claims/<int:claim_id>/dispute", methods=["POST"])
@login_required
def dispute(claim_id):
    c, conn = _claim(claim_id), db.get_db()
    if _role(c) != "owner":
        abort(404)
    reason = request.form.get("reason", "").strip()[:500]
    if c["status"] != "rejected" or c["disputed"]:
        flash("This claim cannot be disputed.", "error")
    elif len(reason) < 10:
        flash("Please explain why you think the decision is wrong (at least 10 characters).", "error")
    else:
        conn.execute("UPDATE claims SET disputed = 1, dispute_reason = ? WHERE id = ?", (reason, claim_id))
        db.notify_admins(f"{g.user['name']} disputed a rejected claim for '{c['found_title']}'.", url_for("admin.verify", claim_id=claim_id), "claim")
        conn.commit()
        flash("An administrator will review your dispute.", "ok")
    return redirect(url_for("handover.claim_view", claim_id=claim_id))


# ------------------------------------------------------------------ handover
def _handover(claim_id):
    c = _claim(claim_id)
    role = _role(c)
    h = db.get_db().execute("SELECT * FROM handovers WHERE claim_id = ?", (claim_id,)).fetchone()
    if h is None:
        flash("The handover opens after the claim has been approved.", "error")
        abort(404)
    return c, h, role


@bp.route("/handover/<int:claim_id>")
@login_required
def view(claim_id):
    c, h, role = _handover(claim_id)
    events = db.get_db().execute("SELECT e.*, u.name FROM handover_events e LEFT JOIN users u ON u.id = e.user_id WHERE e.handover_id = ? ORDER BY e.id", (h["id"],)).fetchall()
    qr = None
    if role == "owner" and h["status"] == "pending" and segno is not None:
        qr = segno.make(url_for("handover.scan", token=h["token"], _external=True), error="m").svg_inline(scale=6, dark="#0b2a55", border=3)
        qr = re.sub(r'<svg width="(\d+)" height="(\d+)"', r'<svg viewBox="0 0 \1 \2" width="\1" height="\2"', qr, count=1)     # segno omits the viewBox; without it CSS scaling would clip the code
    return render_template("claims/handover.html", c=c, h=h, role=role, qr=qr, events=events)


def _maybe_complete(conn, claim_id, h):
    fresh = conn.execute("SELECT * FROM handovers WHERE id = ?", (h["id"],)).fetchone()
    if fresh["finder_confirmed_at"] and fresh["owner_confirmed_at"] and fresh["status"] == "pending":
        cs.complete(conn, claim_id, "both")
        return True
    return False


@bp.route("/handover/<int:claim_id>/owner-confirm", methods=["POST"])
@login_required
def owner_confirm(claim_id):
    c, h, role = _handover(claim_id)
    conn = db.get_db()
    if role != "owner":
        abort(404)
    if h["status"] != "pending":
        flash("This handover is already finished.", "error")
    elif h["owner_confirmed_at"]:
        flash("You already confirmed.", "ok")
    else:
        conn.execute("UPDATE handovers SET owner_confirmed_at = CURRENT_TIMESTAMP WHERE id = ?", (h["id"],))
        cs.handover_event(conn, h["id"], g.user["id"], "owner_confirmed")
        if _maybe_complete(conn, claim_id, h):
            flash("Both of you confirmed. The item is now marked RETURNED.", "ok")
        else:
            db.notify(c["finder_id"], f"The owner confirmed receiving '{c['found_title']}'. Please confirm the handover with the code to finish.", url_for("handover.view", claim_id=claim_id), "handover")
            flash("Thanks! Waiting for the finder to confirm with the handover code.", "ok")
        conn.commit()
    return redirect(url_for("handover.view", claim_id=claim_id))


def _finder_confirm(conn, c, h, method):
    conn.execute("UPDATE handovers SET finder_confirmed_at = CURRENT_TIMESTAMP, finder_method = ? WHERE id = ?", (method, h["id"]))
    cs.handover_event(conn, h["id"], g.user["id"], "finder_confirmed_" + method)
    if _maybe_complete(conn, c["id"], h):
        return "Both of you confirmed. The item is now marked RETURNED."
    db.notify(c["user_id"], f"The finder confirmed the handover of '{c['found_title']}'. Please confirm that you received it.", url_for("handover.view", claim_id=c["id"]), "handover")
    return "Confirmed. Waiting for the owner to confirm they received the item."


@bp.route("/handover/<int:claim_id>/finder-confirm", methods=["POST"])
@login_required
def finder_confirm(claim_id):
    c, h, role = _handover(claim_id)
    conn = db.get_db()
    if role != "finder":
        abort(404)
    typed = "".join(request.form.get("code", "").split()).upper()
    tries = conn.execute("SELECT COUNT(*) FROM handover_events WHERE handover_id = ? AND user_id = ? AND event = 'wrong_code' AND created_at >= datetime('now', '-10 minutes')", (h["id"], g.user["id"])).fetchone()[0]
    if h["status"] != "pending":
        flash("This handover is already finished.", "error")
    elif h["finder_confirmed_at"]:
        flash("You already confirmed.", "ok")
    elif tries >= MAX_CODE_TRIES:
        flash("Too many wrong codes. Please wait ten minutes or ask an administrator.", "error")
    elif typed != h["code"]:
        cs.handover_event(conn, h["id"], g.user["id"], "wrong_code")
        conn.commit()
        flash("That code is not correct. Ask the owner to show the code or QR code on their handover page.", "error")
    else:
        flash(_finder_confirm(conn, c, h, "code"), "ok")
        conn.commit()
    return redirect(url_for("handover.view", claim_id=claim_id))


@bp.route("/handover/scan/<token>", methods=["GET", "POST"])
@login_required
def scan(token):
    """The owner shows the QR code; the finder scans it with their phone (logged in) and confirms."""
    conn = db.get_db()
    h = conn.execute("SELECT * FROM handovers WHERE token = ?", (token,)).fetchone()
    if h is None:
        abort(404)
    c = _claim(h["claim_id"])
    if g.user["id"] != c["finder_id"]:
        abort(404)
    if request.method == "POST":
        if h["status"] != "pending" or h["finder_confirmed_at"]:
            flash("Nothing to confirm: this handover is finished or already confirmed.", "ok")
        else:
            flash(_finder_confirm(conn, c, h, "qr"), "ok")
        conn.commit()
        return redirect(url_for("handover.view", claim_id=c["id"]))
    cs.handover_event(conn, h["id"], g.user["id"], "qr_scanned")
    conn.commit()
    return render_template("claims/scan.html", c=c, h=h)
