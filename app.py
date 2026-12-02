"""CampusFind - AI-powered lost-and-found for campuses (Flask + SQLite + TF-IDF)."""
import os
import secrets
import time
from datetime import date, datetime
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import db
from matching_service import candidate_matches, notify_matches

CATEGORIES = ["Wallet / Cards", "Electronics", "Books / Stationery", "Bottle / Lunchbox",
              "Keys", "ID card", "Clothing / Accessories", "Spectacles", "Other"]
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}


def _persistent_key(folder):
    """Random secret key created once and kept in the (git-ignored) instance folder."""
    path = os.path.join(folder, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as fh:
            fh.write(secrets.token_hex(32))
    return open(path).read().strip()


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        DATABASE=os.path.join(app.instance_path, "campusfind.db"),
        UPLOAD_FOLDER=os.path.join(app.static_folder, "uploads"),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,  # 4 MB uploads
    )
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or _persistent_key(app.instance_path)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    db.init_app(app)

    # ---------- security ----------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        if request.method == "POST" and app.config.get("CSRF_ENABLED", True):
            sent = request.form.get("csrf_token", "").encode()
            expected = session.get("csrf", "").encode()
            if not expected or not secrets.compare_digest(sent, expected):
                abort(400, "Invalid or missing security token. Reload the page and try again.")

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com")
        return resp

    # ---------- helpers ----------
    @app.before_request
    def load_user():
        uid = session.get("user_id")
        g.user = db.get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone() if uid else None

    def login_required(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if g.user is None:
                flash("Please log in first.", "error")
                return redirect(url_for("login"))
            return view(*a, **kw)
        return wrapped

    def admin_required(view):
        @wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if g.user["role"] != "admin":
                abort(403)
            return view(*a, **kw)
        return wrapped

    def save_photo(file):
        if not file or not file.filename:
            return None
        ext = secure_filename(file.filename).rsplit(".", 1)[-1].lower()
        if ext not in ALLOWED_EXT:
            raise ValueError("Photo must be a PNG, JPG or WEBP image.")
        name = f"{secrets.token_hex(8)}.{ext}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
        return name

    def get_item(item_id):
        item = db.get_db().execute(
            "SELECT i.*, u.name AS reporter FROM items i JOIN users u ON u.id = i.user_id WHERE i.id = ?",
            (item_id,)).fetchone()
        if item is None:
            abort(404)
        return item

    def can_see_private(item):
        return g.user is not None and (g.user["role"] == "admin" or g.user["id"] == item["user_id"])

    def unread_count():
        if g.user is None:
            return 0
        return db.get_db().execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                                   (g.user["id"],)).fetchone()[0]

    app.jinja_env.globals.update(can_see_private=can_see_private, categories=CATEGORIES, unread_count=unread_count)
    attempts = {}   # (ip, email) -> timestamps of recent failed logins

    def too_many_attempts(key):
        now = time.time()
        recent = [t for t in attempts.get(key, []) if now - t < 300]
        attempts[key] = recent
        return len(recent) >= app.config.get("LOGIN_MAX_ATTEMPTS", 5)

    # ---------- public pages ----------
    @app.route("/")
    def index():
        conn = db.get_db()
        stats = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM items GROUP BY status")}
        recent = conn.execute("SELECT * FROM items ORDER BY id DESC LIMIT 6").fetchall()
        return render_template("index.html", stats=stats, recent=recent)

    @app.route("/items")
    def items():
        q = request.args.get("q", "").strip()
        kind = request.args.get("kind", "")
        category = request.args.get("category", "")
        status = request.args.get("status", "")
        sql, params = "SELECT * FROM items WHERE 1=1", []
        if q:
            sql += " AND (title LIKE ? OR description LIKE ? OR location LIKE ?)"
            params += [f"%{q}%"] * 3
        for col, val in (("kind", kind), ("category", category), ("status", status)):
            if val:
                sql += f" AND {col} = ?"
                params.append(val)
        rows = db.get_db().execute(sql + " ORDER BY event_date DESC, id DESC", params).fetchall()
        return render_template("items.html", items=rows, q=q, kind=kind, category=category, status=status)

    @app.route("/items/<int:item_id>")
    def item_detail(item_id):
        item = get_item(item_id)
        conn = db.get_db()
        matches, my_claim = [], None
        if can_see_private(item) and item["status"] == "open":
            matches = candidate_matches(conn, item)
        if g.user:
            my_claim = conn.execute("SELECT * FROM claims WHERE item_id = ? AND user_id = ? ORDER BY id DESC",
                                    (item_id, g.user["id"])).fetchone()
        history = conn.execute("SELECT * FROM history WHERE item_id = ? ORDER BY id", (item_id,)).fetchall()
        return render_template("item_detail.html", item=item, matches=matches, my_claim=my_claim, history=history)

    # ---------- auth ----------
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if len(name) < 2 or "@" not in email or len(password) < 6:
                flash("Enter a name, a valid email, and a password of at least 6 characters.", "error")
            elif db.get_db().execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                flash("That email is already registered.", "error")
            else:
                conn = db.get_db()
                cur = conn.execute("INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                                   (name, email, generate_password_hash(password)))
                conn.commit()
                session.clear()
                session["user_id"] = cur.lastrowid
                flash("Welcome to CampusFind!", "ok")
                return redirect(url_for("index"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            key = (request.remote_addr, email)
            if too_many_attempts(key):
                flash("Too many failed attempts. Please wait a few minutes and try again.", "error")
                return render_template("login.html"), 429
            user = db.get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                attempts.pop(key, None)
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("index"))
            attempts.setdefault(key, []).append(time.time())
            flash("Invalid email or password.", "error")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("index"))

    # ---------- reporting ----------
    @app.route("/report/<kind>", methods=["GET", "POST"])
    @login_required
    def report(kind):
        if kind not in ("lost", "found"):
            abort(404)
        form = request.form
        if request.method == "POST":
            errors = []
            title = form.get("title", "").strip()
            description = form.get("description", "").strip()
            location = form.get("location", "").strip()
            category = form.get("category", "")
            private = form.get("private_details", "").strip()
            try:
                event_date = date.fromisoformat(form.get("event_date", ""))
                if event_date > date.today():
                    errors.append("Date cannot be in the future.")
            except ValueError:
                errors.append("Enter a valid date.")
                event_date = None
            if len(title) < 3:
                errors.append("Title must be at least 3 characters.")
            if len(description) < 10:
                errors.append("Description must be at least 10 characters.")
            if not location:
                errors.append("Location is required.")
            if category not in CATEGORIES:
                errors.append("Choose a category.")
            photo = None
            if not errors:
                try:
                    photo = save_photo(request.files.get("photo"))
                except ValueError as exc:
                    errors.append(str(exc))
            if errors:
                for e in errors:
                    flash(e, "error")
            else:
                conn = db.get_db()
                cur = conn.execute(
                    "INSERT INTO items (kind, title, description, category, location, event_date, "
                    "private_details, photo, user_id) VALUES (?,?,?,?,?,?,?,?,?)",
                    (kind, title, description, category, location, event_date.isoformat(),
                     private or None, photo, g.user["id"]))
                db.log_status(cur.lastrowid, f"Reported as {kind} by {g.user['name']}")
                notify_matches(conn, cur.lastrowid)   # alert both owners about strong matches
                conn.commit()
                flash("Report submitted.", "ok")
                return redirect(url_for("item_detail", item_id=cur.lastrowid))
        return render_template("report.html", kind=kind, form=form, today=date.today().isoformat())

    @app.route("/items/<int:item_id>/claim", methods=["POST"])
    @login_required
    def claim(item_id):
        item = get_item(item_id)
        proof = request.form.get("proof", "").strip()
        conn = db.get_db()
        if item["kind"] != "found" or item["status"] != "open":
            flash("Only open found items can be claimed.", "error")
        elif item["user_id"] == g.user["id"]:
            flash("You cannot claim an item you reported.", "error")
        elif len(proof) < 10:
            flash("Describe identifying details (at least 10 characters) so the admin can verify ownership.", "error")
        elif conn.execute("SELECT 1 FROM claims WHERE item_id=? AND user_id=? AND status='pending'",
                          (item_id, g.user["id"])).fetchone():
            flash("You already have a pending claim for this item.", "error")
        else:
            conn.execute("INSERT INTO claims (item_id, user_id, proof) VALUES (?,?,?)",
                         (item_id, g.user["id"], proof))
            db.log_status(item_id, f"Claim submitted by {g.user['name']}")
            conn.commit()
            flash("Claim submitted. An admin will review it.", "ok")
        return redirect(url_for("item_detail", item_id=item_id))

    @app.route("/my")
    @login_required
    def my_activity():
        conn = db.get_db()
        mine = conn.execute("SELECT * FROM items WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)).fetchall()
        claims = conn.execute("SELECT c.*, i.title FROM claims c JOIN items i ON i.id = c.item_id "
                              "WHERE c.user_id = ? ORDER BY c.id DESC", (g.user["id"],)).fetchall()
        return render_template("my.html", mine=mine, claims=claims)

    @app.route("/notifications", methods=["GET", "POST"])
    @login_required
    def notifications():
        conn = db.get_db()
        if request.method == "POST":
            conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
            conn.commit()
            return redirect(url_for("notifications"))
        rows = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)).fetchall()
        return render_template("notifications.html", rows=rows)

    # ---------- admin ----------
    @app.route("/admin")
    @admin_required
    def admin():
        conn = db.get_db()
        pending = conn.execute(
            "SELECT c.*, i.title, i.private_details, u.name AS claimant FROM claims c "
            "JOIN items i ON i.id = c.item_id JOIN users u ON u.id = c.user_id "
            "WHERE c.status = 'pending' ORDER BY c.id").fetchall()
        claimed = conn.execute("SELECT * FROM items WHERE status = 'claimed' ORDER BY id DESC").fetchall()
        everything = conn.execute("SELECT * FROM items ORDER BY id DESC").fetchall()
        return render_template("admin.html", pending=pending, claimed=claimed, everything=everything)

    @app.route("/admin/claims/<int:claim_id>/<action>", methods=["POST"])
    @admin_required
    def review_claim(claim_id, action):
        if action not in ("approve", "reject"):
            abort(404)
        conn = db.get_db()
        c = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if c is None or c["status"] != "pending":
            abort(404)
        if action == "approve":
            conn.execute("UPDATE claims SET status='approved' WHERE id=?", (claim_id,))
            conn.execute("UPDATE claims SET status='rejected' WHERE item_id=? AND id!=? AND status='pending'",
                         (c["item_id"], claim_id))
            conn.execute("UPDATE items SET status='claimed' WHERE id=?", (c["item_id"],))
            db.log_status(c["item_id"], "Claim approved by admin")
        else:
            conn.execute("UPDATE claims SET status='rejected' WHERE id=?", (claim_id,))
            db.log_status(c["item_id"], "Claim rejected by admin")
        conn.commit()
        return redirect(url_for("admin"))

    @app.route("/admin/items/<int:item_id>/<action>", methods=["POST"])
    @admin_required
    def moderate_item(item_id, action):
        get_item(item_id)
        conn = db.get_db()
        if action == "returned":
            conn.execute("UPDATE items SET status='returned' WHERE id=?", (item_id,))
            db.log_status(item_id, "Item returned to owner")
        elif action == "delete":
            conn.execute("DELETE FROM items WHERE id=?", (item_id,))
        else:
            abort(404)
        conn.commit()
        return redirect(url_for("admin"))

    @app.template_filter("pct")
    def pct(score):
        return f"{score * 100:.0f}%"

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
