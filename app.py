"""CampusFind - AI-powered lost-and-found system for campuses (Flask + SQLite + hybrid TF-IDF matching)."""
import os
import secrets

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for

import db
from helpers import CATEGORIES, DEPARTMENTS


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
        SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",   # set to 1 when served over HTTPS
        DATABASE=os.path.join(app.instance_path, "campusfind.db"),
        UPLOAD_FOLDER=os.path.join(app.static_folder, "uploads"),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,                 # 4 MB uploads
        DEMO_RESET_LINKS=True,                              # no e-mail server: show the reset link on screen (demo only)
    )
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or _persistent_key(app.instance_path)
    db.init_app(app)

    # ---------- security ----------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def load_user_and_check_csrf():
        uid = session.get("user_id")
        g.user = db.get_db().execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (uid,)).fetchone() if uid else None
        if uid and g.user is None:
            session.clear()
        if request.method == "POST" and app.config.get("CSRF_ENABLED", True):
            sent = (request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or "").encode()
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

    # ---------- template helpers ----------
    from matcher import match_level

    def unread_count():
        if g.user is None:
            return 0
        return db.get_db().execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (g.user["id"],)).fetchone()[0]

    app.jinja_env.globals.update(unread_count=unread_count, categories=CATEGORIES, departments=DEPARTMENTS, match_level=match_level)
    app.jinja_env.filters["pct"] = lambda s: f"{s * 100:.0f}%"

    # ---------- blueprints ----------
    from auth import bp as auth_bp
    from student import bp as student_bp
    from admin import bp as admin_bp
    from chat import bp as chat_bp
    for bp in (auth_bp, student_bp, admin_bp, chat_bp):
        app.register_blueprint(bp)

    @app.route("/")
    def index():
        stats = {r["k"]: r["n"] for r in db.get_db().execute(
            "SELECT 'lost' k, COUNT(*) n FROM lost_items UNION ALL SELECT 'found', COUNT(*) FROM found_items "
            "UNION ALL SELECT 'returned', (SELECT COUNT(*) FROM found_items WHERE status='returned')")}
        return render_template("landing.html", stats=stats)

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", code=403, message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="We could not find that page."), 404

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("error.html", code=400, message=getattr(e, "description", "Bad request.")), 400

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("error.html", code=413, message="That file is too large (maximum 4 MB)."), 413

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
