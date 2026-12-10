"""Registration, login (e-mail or USN), logout, password reset and profile."""
import hashlib
import re
import secrets
import time

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db
from helpers import DEPARTMENTS, PASSWORD_RULE, USER_TYPES, delete_image, login_required, save_image, strong_password

bp = Blueprint("auth", __name__)
def _store():
    """(ip, identifier) -> timestamps of recent failed logins; kept per application instance."""
    return current_app.extensions.setdefault("login_attempts", {})


def _blocked(key):
    now, store = time.time(), _store()
    recent = [t for t in store.get(key, []) if now - t < 300]
    store[key] = recent
    return len(recent) >= current_app.config.get("LOGIN_MAX_ATTEMPTS", 5)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if db.get_setting("registration_open", "1") != "1":
        flash("Registration is currently closed by the administrator.", "error")
        return redirect(url_for("auth.login"))
    f = request.form
    if request.method == "POST":
        name, usn = f.get("name", "").strip(), f.get("usn", "").strip().upper()
        email, dept = f.get("email", "").strip().lower(), f.get("department", "")
        pw, confirm = f.get("password", ""), f.get("confirm", "")
        utype = f.get("user_type", "student")
        errors = []
        if utype not in USER_TYPES:
            errors.append("Choose whether you are a student, faculty member or administrative staff.")
            utype = "student"
        if not 2 <= len(name) <= 60:
            errors.append("Enter your full name.")
        if utype == "student" and not re.fullmatch(r"[A-Z0-9]{6,15}", usn):
            errors.append("Student USN / ID must be 6 to 15 letters or digits.")
        elif utype != "student" and not re.fullmatch(r"[A-Z0-9][A-Z0-9/-]{3,19}", usn):
            errors.append("Employee ID must be 4 to 20 letters, digits, '-' or '/'.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errors.append("Enter a valid college e-mail address.")
        domain = db.get_setting("email_domain", "").strip().lower().lstrip("@")
        if domain and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) and not email.endswith("@" + domain):
            errors.append(f"Use your college e-mail address (ending in @{domain}).")
        if dept not in DEPARTMENTS:
            errors.append("Choose your department.")
        semester = 0
        if utype == "student":
            if not f.get("semester", "").isdigit() or not 1 <= int(f["semester"]) <= 8:
                errors.append("Choose your semester (1 to 8).")
            else:
                semester = int(f["semester"])
        if not strong_password(pw):
            errors.append(PASSWORD_RULE)
        elif pw != confirm:
            errors.append("Passwords do not match.")
        conn = db.get_db()
        if not errors and conn.execute("SELECT 1 FROM users WHERE email = ? OR usn = ?", (email, usn)).fetchone():
            errors.append("That e-mail or USN is already registered.")
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            cur = conn.execute("INSERT INTO users (name, usn, email, department, semester, password_hash, user_type) VALUES (?,?,?,?,?,?,?)",
                               (name, usn, email, dept, semester, generate_password_hash(pw), utype))
            conn.commit()
            session.clear()
            session["user_id"] = cur.lastrowid
            flash("Welcome to CampusFind!", "ok")
            return redirect(url_for("student.dashboard"))
    return render_template("register.html", form=f)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ident = request.form.get("identifier", "").strip().lower()
        key = (request.remote_addr, ident)
        if _blocked(key):
            flash("Too many failed attempts. Please wait a few minutes and try again.", "error")
            return render_template("login.html"), 429
        user = db.get_db().execute("SELECT * FROM users WHERE (lower(email) = ? OR lower(usn) = ?) AND is_active = 1", (ident, ident)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            _store().pop(key, None)
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("admin.dashboard" if user["role"] == "admin" else "student.dashboard"))
        _store().setdefault(key, []).append(time.time())
        flash("Invalid credentials, or the account is disabled.", "error")
    return render_template("login.html")


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    link = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db.get_db().execute("SELECT id FROM users WHERE lower(email) = ? AND is_active = 1", (email,)).fetchone()
        if user:
            token = secrets.token_urlsafe(24)
            db.get_db().execute("INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?,?,?)",
                                (user["id"], hashlib.sha256(token.encode()).hexdigest(), time.time() + 1800))
            db.get_db().commit()
            if current_app.config["DEMO_RESET_LINKS"]:
                link = url_for("auth.reset", token=token)      # production: e-mail this instead of showing it
        flash("If that e-mail is registered, a password reset link has been created (valid for 30 minutes).", "ok")
    return render_template("forgot.html", link=link)


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    conn = db.get_db()
    row = conn.execute("SELECT * FROM password_resets WHERE token_hash = ? AND used = 0 AND expires_at > ?",
                       (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    if row is None:
        flash("This reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot"))
    if request.method == "POST":
        pw = request.form.get("password", "")
        if not strong_password(pw):
            flash(PASSWORD_RULE, "error")
        elif pw != request.form.get("confirm", ""):
            flash("Passwords do not match.", "error")
        else:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(pw), row["user_id"]))
            conn.execute("UPDATE password_resets SET used = 1 WHERE id = ?", (row["id"],))
            conn.commit()
            flash("Password updated. You can log in now.", "ok")
            return redirect(url_for("auth.login"))
    return render_template("reset.html")


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        f, conn = request.form, db.get_db()
        if f.get("action") == "password":
            if not check_password_hash(g.user["password_hash"], f.get("current", "")):
                flash("Current password is incorrect.", "error")
            elif not strong_password(f.get("password", "")):
                flash(PASSWORD_RULE, "error")
            elif f["password"] != f.get("confirm", ""):
                flash("Passwords do not match.", "error")
            else:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(f["password"]), g.user["id"]))
                conn.commit()
                flash("Password changed.", "ok")
        elif f.get("action") == "avatar":
            try:
                new = save_image(request.files.get("avatar"))
            except ValueError as exc:
                flash(str(exc), "error")
                return redirect(url_for("auth.profile"))
            if new or f.get("remove_avatar") == "1":
                delete_image(g.user["avatar"])
                conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (new, g.user["id"]))
                conn.commit()
                flash("Profile picture updated." if new else "Profile picture removed.", "ok")
            else:
                flash("Choose a picture first.", "error")
        else:
            name, student = f.get("name", "").strip(), g.user["user_type"] == "student"
            sem_ok = (f.get("semester", "").isdigit() and 1 <= int(f["semester"]) <= 8) if student else True
            if not 2 <= len(name) <= 60 or f.get("department") not in DEPARTMENTS or not sem_ok:
                flash("Check your name, department and semester.", "error")
            else:
                conn.execute("UPDATE users SET name = ?, department = ?, semester = ? WHERE id = ?", (name, f["department"], int(f["semester"]) if student else 0, g.user["id"]))
                conn.commit()
                flash("Profile updated.", "ok")
        return redirect(url_for("auth.profile"))
    conn, uid = db.get_db(), g.user["id"]
    history = {"lost": conn.execute("SELECT COUNT(*) FROM lost_items WHERE user_id = ?", (uid,)).fetchone()[0], "found": conn.execute("SELECT COUNT(*) FROM found_items WHERE user_id = ?", (uid,)).fetchone()[0],
               "returned": conn.execute("SELECT (SELECT COUNT(*) FROM lost_items WHERE user_id = ? AND status = 'returned') + (SELECT COUNT(*) FROM found_items WHERE user_id = ? AND status = 'returned')", (uid, uid)).fetchone()[0]}
    return render_template("student/profile.html", history=history)
