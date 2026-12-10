"""CampusFind - AI-powered lost-and-found system for campuses (Flask + SQLite + hybrid TF-IDF matching)."""
import os
import secrets

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for

import campus
import db
from names import first_name
import timeutil
from helpers import CATEGORIES, CATEGORY_ICONS, DEPARTMENTS, USER_TYPES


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
        MAX_CONTENT_LENGTH=18 * 1024 * 1024,                # up to 4 photos of 4 MB each (each photo is checked separately)
        IMAGE_BACKEND=None,                                 # None = use the IMAGE_BACKEND environment variable (auto | clip | basic | off)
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

    def pending_reports():
        return db.pending_report_count() if g.user is not None and g.user["role"] == "admin" else 0

    def unread_messages():
        if g.user is None:
            return 0
        return db.get_db().execute("SELECT COUNT(*) FROM messages m JOIN conversations c ON c.id = m.conversation_id WHERE m.read_at IS NULL AND m.sender_id != ? "
                                   "AND (c.owner_id = ? OR c.finder_id = ?)", (g.user["id"],) * 3).fetchone()[0]

    def tz():
        if "tz" not in g:
            g.tz = db.get_setting("timezone", timeutil.DEFAULT_TZ)
        return g.tz

    app.jinja_env.globals.update(pending_reports=pending_reports, unread_count=unread_count, unread_messages=unread_messages, categories=CATEGORIES, departments=DEPARTMENTS,
                                 category_icons=CATEGORY_ICONS, match_level=match_level, location_types=campus.LOCATION_TYPES, buildings=campus.BUILDINGS, floors=campus.FLOORS,
                                 colors=campus.COLORS, user_types=USER_TYPES, location_text=campus.location_text)
    app.jinja_env.filters["first_name"] = first_name
    app.jinja_env.filters["pct"] = lambda s: f"{s * 100:.0f}%"
    app.jinja_env.filters["local_date"] = lambda v: timeutil.local_date(v, tz())       # 08 December 2026
    app.jinja_env.filters["local_time"] = lambda v: timeutil.local_time(v, tz())       # 03:45 PM
    app.jinja_env.filters["local_dt"] = lambda v: timeutil.local_dt(v, tz())           # 08 Dec 2026, 03:45 PM
    app.jinja_env.filters["short_day"] = lambda v: timeutil.short_day(v, tz())
    app.jinja_env.filters["day_date"] = timeutil.event_date                             # the item's own lost/found date
    app.jinja_env.filters["clock"] = timeutil.event_clock
    app.jinja_env.filters["count_group"] = lambda rows, key: sum(1 for r in rows if key in (r.get("groups") or r["kind"]).split())
    app.jinja_env.filters["yn"] = lambda v: "Not available" if v is None else ("Yes" if v else "No")

    # ---------- blueprints ----------
    from auth import bp as auth_bp
    from student import bp as student_bp
    from admin import bp as admin_bp
    from chat import bp as chat_bp
    from messaging import bp as messaging_bp
    from handover import bp as handover_bp
    from api import bp as api_bp
    for bp in (auth_bp, student_bp, admin_bp, chat_bp, messaging_bp, handover_bp, api_bp):
        app.register_blueprint(bp)

    @app.route("/")
    def index():
        stats = {r["k"]: r["n"] for r in db.get_db().execute(
            "SELECT 'lost' k, COUNT(*) n FROM lost_items WHERE verification = 'verified' AND hidden = 0 UNION ALL SELECT 'found', COUNT(*) FROM found_items WHERE verification = 'verified' AND hidden = 0 "
            "UNION ALL SELECT 'returned', (SELECT COUNT(*) FROM found_items WHERE status='returned') + (SELECT COUNT(*) FROM lost_items WHERE outcome = 'recovered')")}
        latest = db.get_db().execute(
            "SELECT f.*, u.name AS reporter, 'found' AS kind, 0 AS is_new FROM found_items f JOIN users u ON u.id = f.user_id "
            "WHERE f.status = 'open' AND f.verification = 'verified' AND f.hidden = 0 AND f.is_active = 1 ORDER BY f.id DESC LIMIT 4").fetchall()     # private_details is never rendered
        latest = [dict(r, state="FOUND", state_css="found", groups="found") for r in latest]
        return render_template("landing.html", stats=stats, latest=latest)

    @app.route("/campus-map")
    def campus_map():
        """Schematic map: how many live lost/found reports each building has; every box links to the filtered list."""
        conn, rows = db.get_db(), []
        for kind, tbl in db.TABLE.items():
            rows += [(kind, r["building"], r["n"]) for r in conn.execute(f"SELECT building, COUNT(*) n FROM {tbl} WHERE verification = 'verified' AND hidden = 0 AND is_active = 1 AND status = 'open' AND building IS NOT NULL AND building != '' GROUP BY building")]
        counts = {b: {"lost": 0, "found": 0} for b in campus.MAP_LAYOUT}
        for kind, b, n in rows:
            counts.setdefault(b, {"lost": 0, "found": 0})[kind] = n
        return render_template("campus_map.html", layout=campus.MAP_LAYOUT, counts=counts)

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
        return render_template("error.html", code=413, message="That upload is too large (maximum 4 MB per photo)."), 413

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
