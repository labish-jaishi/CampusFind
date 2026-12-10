"""In-app contact between the person who lost an item and the person who found it.

* A first message is a CONTACT REQUEST (status pending). The other person can accept, decline or simply reply (which accepts).
* Only the two participants can read a conversation. E-mail addresses, phone numbers and USNs are never shown automatically:
  a person may choose to share contact details inside the conversation ("Share my contact details").
* No external service is needed: everything is stored in SQLite and announced through in-app notifications.
"""
import re
import time

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

import db
from names import first_name
from helpers import login_required

bp = Blueprint("messaging", __name__, url_prefix="/messages")
MAX_LEN = 500


def _rate_limited():
    now, store = time.time(), current_app.extensions.setdefault("message_hits", {})
    hits = [t for t in store.get(g.user["id"], []) if now - t < 60]
    if len(hits) >= 10:
        return True
    store[g.user["id"]] = hits + [now]
    return False


def _conversation(cid):
    c = db.get_db().execute(
        "SELECT c.*, o.name AS owner_name, f.name AS finder_name, l.title AS lost_title, fi.title AS found_title FROM conversations c "
        "JOIN users o ON o.id = c.owner_id JOIN users f ON f.id = c.finder_id LEFT JOIN lost_items l ON l.id = c.lost_id LEFT JOIN found_items fi ON fi.id = c.found_id WHERE c.id = ?", (cid,)).fetchone()
    if c is None or g.user["id"] not in (c["owner_id"], c["finder_id"]):
        abort(404)       # a stranger (or an administrator) cannot tell the conversation exists
    return c


def _other(c):
    return (c["finder_id"], c["finder_name"]) if g.user["id"] == c["owner_id"] else (c["owner_id"], c["owner_name"])


def _topic(c):
    return c["found_title"] or c["lost_title"] or "an item"


def _post(conn, c, body, kind="text"):
    conn.execute("INSERT INTO messages (conversation_id, sender_id, body, kind) VALUES (?,?,?,?)", (c["id"], g.user["id"], body, kind))
    conn.execute("UPDATE conversations SET last_message_at = CURRENT_TIMESTAMP WHERE id = ?", (c["id"],))
    other_id, _ = _other(c)
    link = url_for("messaging.thread", cid=c["id"])
    if not conn.execute("SELECT 1 FROM notifications WHERE user_id = ? AND link = ? AND is_read = 0 AND kind = 'message'", (other_id, link)).fetchone():
        db.notify(other_id, f"New message from {first_name(g.user['name'])} about '{_topic(c)}'.", link, "message")


@bp.route("/")
@login_required
def inbox():
    uid = g.user["id"]
    rows = db.get_db().execute(
        "SELECT c.*, o.name AS owner_name, f.name AS finder_name, COALESCE(fi.title, l.title) AS topic, "
        "(SELECT body FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS last_body, "
        "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id AND m.sender_id != ? AND m.read_at IS NULL) AS unread "
        "FROM conversations c JOIN users o ON o.id = c.owner_id JOIN users f ON f.id = c.finder_id LEFT JOIN lost_items l ON l.id = c.lost_id LEFT JOIN found_items fi ON fi.id = c.found_id "
        "WHERE c.owner_id = ? OR c.finder_id = ? ORDER BY c.last_message_at DESC, c.id DESC", (uid, uid, uid)).fetchall()
    return render_template("messages/inbox.html", rows=rows)


@bp.route("/<int:cid>")
@login_required
def thread(cid):
    c, conn = _conversation(cid), db.get_db()
    conn.execute("UPDATE messages SET read_at = CURRENT_TIMESTAMP WHERE conversation_id = ? AND sender_id != ? AND read_at IS NULL", (cid, g.user["id"]))
    conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND link = ? AND kind = 'message'", (g.user["id"], url_for("messaging.thread", cid=cid)))
    conn.commit()
    msgs = conn.execute("SELECT m.*, u.name AS sender FROM messages m JOIN users u ON u.id = m.sender_id WHERE m.conversation_id = ? ORDER BY m.id", (cid,)).fetchall()
    first_sender = msgs[0]["sender_id"] if msgs else c["initiated_by"]
    can_send = c["status"] == "accepted" or (c["status"] == "pending" and g.user["id"] != first_sender)
    other_id, other_name = _other(c)
    claim = None
    if c["found_id"]:
        claim = conn.execute("SELECT id, status FROM claims WHERE found_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1", (c["found_id"], c["owner_id"])).fetchone()
    return render_template("messages/thread.html", c=c, msgs=msgs, can_send=can_send, awaiting=c["status"] == "pending" and g.user["id"] == first_sender,
                           i_must_respond=c["status"] == "pending" and g.user["id"] != first_sender, other_name=other_name, topic=_topic(c), claim=claim)


@bp.route("/start/<kind>/<int:item_id>", methods=["POST"])
@login_required
def start(kind, item_id):
    """Contact Finder (from a found report) or Contact Owner (from a lost report), optionally naming one of your own reports as context."""
    if kind not in db.TABLE or g.user["role"] == "admin":
        abort(404)
    conn = db.get_db()
    item = conn.execute(f"SELECT * FROM {db.TABLE[kind]} WHERE id = ?", (item_id,)).fetchone()
    if item is None or item["verification"] != "verified" or item["hidden"] or not item["is_active"]:
        abort(404)
    body = request.form.get("body", "").strip()
    back = url_for("student.found_detail" if kind == "found" else "student.lost_detail", item_id=item_id)
    if item["user_id"] == g.user["id"]:
        flash("This is your own report.", "error")
        return redirect(back)
    if not 1 <= len(body) <= MAX_LEN:
        flash(f"Write a short message (1 to {MAX_LEN} characters).", "error")
        return redirect(request.form.get("next") if (request.form.get("next") or "").startswith("/") else back)
    other_kind = "lost" if kind == "found" else "found"
    ctx = request.form.get("context_id", "")
    context = conn.execute(f"SELECT id FROM {db.TABLE[other_kind]} WHERE id = ? AND user_id = ?", (ctx if ctx.isdigit() else -1, g.user["id"])).fetchone() if ctx else None
    owner, finder = (g.user["id"], item["user_id"]) if kind == "found" else (item["user_id"], g.user["id"])
    lost_id, found_id = (context["id"] if context else None, item_id) if kind == "found" else (item_id, context["id"] if context else None)
    col = "found_id" if kind == "found" else "lost_id"
    c = conn.execute(f"SELECT * FROM conversations WHERE owner_id = ? AND finder_id = ? AND {col} = ? ORDER BY id DESC LIMIT 1", (owner, finder, item_id)).fetchone()
    if c is None:
        cid = conn.execute("INSERT INTO conversations (owner_id, finder_id, lost_id, found_id, initiated_by) VALUES (?,?,?,?,?)", (owner, finder, lost_id, found_id, g.user["id"])).lastrowid
        c = conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone()
        db.notify(item["user_id"], f"{first_name(g.user['name'])} sent you a contact request about '{item['title']}'.", url_for("messaging.thread", cid=cid), "message")
        conn.execute("INSERT INTO messages (conversation_id, sender_id, body) VALUES (?,?,?)", (cid, g.user["id"], body))
        conn.commit()
        flash("Contact request sent. You will be notified when they reply.", "ok")
        return redirect(url_for("messaging.thread", cid=cid))
    return _send(conn, c, body, redirect_to=url_for("messaging.thread", cid=c["id"]))


def _send(conn, c, body, redirect_to):
    first = conn.execute("SELECT sender_id FROM messages WHERE conversation_id = ? ORDER BY id LIMIT 1", (c["id"],)).fetchone()
    first_sender = first["sender_id"] if first else c["initiated_by"]
    if _rate_limited():
        flash("You are sending messages too quickly. Please wait a moment.", "error")
    elif c["status"] == "declined":
        flash("This contact request was declined.", "error")
    elif c["status"] == "pending" and g.user["id"] == first_sender:
        flash("Your contact request is waiting for a reply. You can send more messages once it is accepted.", "error")
    else:
        if c["status"] == "pending":       # replying accepts the request
            conn.execute("UPDATE conversations SET status = 'accepted', responded_at = CURRENT_TIMESTAMP WHERE id = ?", (c["id"],))
        _post(conn, c, body)
        conn.commit()
        flash("Message sent.", "ok")
    return redirect(redirect_to)


@bp.route("/<int:cid>/send", methods=["POST"])
@login_required
def send(cid):
    c = _conversation(cid)
    body = request.form.get("body", "").strip()
    if not 1 <= len(body) <= MAX_LEN:
        flash(f"Write a short message (1 to {MAX_LEN} characters).", "error")
        return redirect(url_for("messaging.thread", cid=cid))
    return _send(db.get_db(), c, body, url_for("messaging.thread", cid=cid))


@bp.route("/<int:cid>/respond/<action>", methods=["POST"])
@login_required
def respond(cid, action):
    c, conn = _conversation(cid), db.get_db()
    if action not in ("accept", "decline"):
        abort(404)
    if c["status"] != "pending" or g.user["id"] == c["initiated_by"]:
        flash("Only the person who received the request can respond to it.", "error")
    else:
        conn.execute("UPDATE conversations SET status = ?, responded_at = CURRENT_TIMESTAMP WHERE id = ?", ("accepted" if action == "accept" else "declined", cid))
        db.notify(c["initiated_by"], f"{first_name(g.user['name'])} {'accepted' if action == 'accept' else 'declined'} your contact request about '{_topic(c)}'.", url_for("messaging.thread", cid=cid), "message")
        conn.commit()
        flash("Request accepted. You can now exchange messages." if action == "accept" else "Request declined.", "ok")
    return redirect(url_for("messaging.thread", cid=cid))


@bp.route("/<int:cid>/share-contact", methods=["POST"])
@login_required
def share_contact(cid):
    """The person chooses what to share; nothing is revealed automatically."""
    c, conn = _conversation(cid), db.get_db()
    parts = []
    if request.form.get("share_email"):
        parts.append(f"E-mail: {g.user['email']}")
    phone = request.form.get("phone", "").strip()
    if phone:
        if not re.fullmatch(r"[+\d][\d\s-]{5,19}", phone):
            flash("Enter a valid phone number, or leave it blank.", "error")
            return redirect(url_for("messaging.thread", cid=cid))
        parts.append(f"Phone: {phone}")
    if c["status"] != "accepted":
        flash("You can share contact details once the request has been accepted.", "error")
    elif not parts:
        flash("Choose what you want to share.", "error")
    else:
        _post(conn, c, "I chose to share my contact details with you. " + "; ".join(parts), kind="contact")
        conn.commit()
        flash("Your contact details were shared in this conversation only.", "ok")
    return redirect(url_for("messaging.thread", cid=cid))
