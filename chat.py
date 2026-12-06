"""JSON endpoints for the floating CampusFind AI Assistant."""
import time

from flask import Blueprint, current_app, g, jsonify, request

import chatbot
import db

bp = Blueprint("chat", __name__, url_prefix="/chat")


@bp.route("/config")
def config():
    return jsonify(welcome=chatbot.WELCOME, suggestions=chatbot.SUGGESTIONS)


@bp.route("", methods=["POST"])
def send():
    now, store = time.time(), current_app.extensions.setdefault("chat_hits", {})     # per-address abuse limit
    hits = [t for t in store.get(request.remote_addr, []) if now - t < 60]
    if len(hits) >= 20:
        return jsonify(error="You are sending messages too quickly. Please wait a moment."), 429
    store[request.remote_addr] = hits + [now]
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()[:500]
    if not message:
        return jsonify(error="Please type a message."), 400
    conn = db.get_db()
    if g.user:
        history = [dict(r) for r in conn.execute("SELECT role, content FROM chat_messages WHERE user_id = ? ORDER BY id DESC LIMIT 8", (g.user["id"],))][::-1]
    else:
        history = [{"role": h["role"], "content": str(h["content"])[:500]} for h in (data.get("history") or [])[-8:]
                   if isinstance(h, dict) and h.get("role") in ("user", "assistant")]
    text, mode = chatbot.reply(message, history, db.get_setting("admin_contact", ""))
    if g.user:
        conn.execute("INSERT INTO chat_messages (user_id, role, content) VALUES (?, 'user', ?)", (g.user["id"], message))
        conn.execute("INSERT INTO chat_messages (user_id, role, content) VALUES (?, 'assistant', ?)", (g.user["id"], text))
        conn.commit()
    return jsonify(reply=text, mode=mode)


@bp.route("/history")
def history():
    if not g.user:
        return jsonify(messages=[])
    rows = db.get_db().execute("SELECT role, content FROM chat_messages WHERE user_id = ? ORDER BY id DESC LIMIT 30", (g.user["id"],)).fetchall()
    return jsonify(messages=[dict(r) for r in rows][::-1])


@bp.route("/clear", methods=["POST"])
def clear():
    if g.user:
        db.get_db().execute("DELETE FROM chat_messages WHERE user_id = ?", (g.user["id"],))
        db.get_db().commit()
    return jsonify(ok=True)
