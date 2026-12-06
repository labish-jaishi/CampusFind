"""Shared constants, decorators and validation helpers."""
import os
import re
import secrets
from datetime import date
from functools import wraps

from flask import abort, current_app, flash, g, redirect, url_for
from werkzeug.utils import secure_filename

CATEGORIES = ["Electronics", "Watches", "Wallets", "ID Cards", "Books", "Bags", "Keys", "Clothing", "Accessories", "Other"]
DEPARTMENTS = ["Artificial Intelligence & Machine Learning", "Computer Science & Engineering", "Information Science & Engineering",
               "Electronics & Communication", "Electrical & Electronics", "Mechanical Engineering", "Civil Engineering", "Other"]
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            flash("Please log in first.", "error")
            return redirect(url_for("auth.login"))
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


def image_type(head):
    """Identify an image by its first bytes (never trust the file extension alone)."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def save_image(file):
    """Validate (extension + real content) and save under a random name. Returns the file name or None."""
    if not file or not file.filename:
        return None
    ext = secure_filename(file.filename).rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXT:
        raise ValueError("Image must be a PNG, JPG or WEBP file.")
    kind = image_type(file.stream.read(12))
    file.stream.seek(0)
    if kind is None or not ((kind == "jpg" and ext in ("jpg", "jpeg")) or kind == ext):
        raise ValueError("The uploaded file is not a valid image.")
    name = f"{secrets.token_hex(8)}.{kind}"
    file.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    return name


def validate_report(form):
    """Return (clean_dict, errors) for a lost/found report form."""
    errors, c = [], {}
    c["title"] = form.get("title", "").strip()
    c["description"] = form.get("description", "").strip()
    c["location"] = form.get("location", "").strip()
    c["category"] = form.get("category", "")
    c["private_details"] = form.get("private_details", "").strip() or None
    if len(c["title"]) < 3 or len(c["title"]) > 80:
        errors.append("Item name must be 3 to 80 characters.")
    if len(c["description"]) < 10 or len(c["description"]) > 1000:
        errors.append("Description must be 10 to 1000 characters.")
    if not c["location"] or len(c["location"]) > 120:
        errors.append("Location is required (up to 120 characters).")
    if c["category"] not in CATEGORIES:
        errors.append("Choose a category.")
    if c["private_details"] and len(c["private_details"]) > 1000:
        errors.append("Private details are too long.")
    try:
        d = date.fromisoformat(form.get("event_date", ""))
        if d > date.today():
            errors.append("Date cannot be in the future.")
        c["event_date"] = d.isoformat()
    except ValueError:
        errors.append("Enter a valid date.")
    return c, errors


PASSWORD_RULE = "Password must be at least 8 characters with a letter and a number."


def strong_password(pw):
    return len(pw) >= 8 and re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)
