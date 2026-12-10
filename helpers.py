"""Shared constants, decorators and validation helpers."""
import os
import re
import secrets
from datetime import date, datetime
from functools import wraps

from flask import abort, current_app, flash, g, redirect, url_for
from werkzeug.utils import secure_filename

import timeutil
from campus import BUILDINGS, COLORS, FLOORS, LOCATION_TYPES

CATEGORIES = ["Electronics", "Watches", "Wallets", "ID Cards", "Books", "Bags", "Keys", "Clothing", "Accessories", "Other"]
DEPARTMENTS = ["Artificial Intelligence & Machine Learning", "Computer Science & Engineering", "Information Science & Engineering",
               "Electronics & Communication", "Electrical & Electronics", "Mechanical Engineering", "Civil Engineering",
               "Administrative Office", "Library", "Other"]
USER_TYPES = {"student": "Student", "faculty": "Faculty member", "staff": "Administrative staff"}
MAX_PHOTOS = 4
MAX_PHOTO_BYTES = 4 * 1024 * 1024
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}
CATEGORY_ICONS = {"Electronics": "🎧", "Watches": "⌚", "Wallets": "👛", "ID Cards": "🪪", "Books": "📚",
                  "Bags": "🎒", "Keys": "🔑", "Clothing": "👕", "Accessories": "🕶️", "Other": "📦"}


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
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > MAX_PHOTO_BYTES:
        raise ValueError("Each photo must be 4 MB or smaller.")
    kind = image_type(file.stream.read(12))
    file.stream.seek(0)
    if kind is None or not ((kind == "jpg" and ext in ("jpg", "jpeg")) or kind == ext):
        raise ValueError("The uploaded file is not a valid image.")
    name = f"{secrets.token_hex(8)}.{kind}"
    file.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    return name


def save_images(files):
    """Validate and save up to MAX_PHOTOS photos (from `images` and the older single `image` field). All-or-nothing."""
    files = [f for f in files if f and f.filename]
    if len(files) > MAX_PHOTOS:
        raise ValueError(f"You can upload up to {MAX_PHOTOS} photos.")
    saved = []
    try:
        for f in files:
            saved.append(save_image(f))
    except ValueError:
        for name in saved:
            delete_image(name)
        raise
    return saved


def delete_image(name):
    """Remove an uploaded image file (safe: only a bare file name inside the upload folder)."""
    if not name or name != os.path.basename(name):
        return
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], name)
    try:
        os.remove(path)
    except OSError:
        pass


def validate_report(form, tzname=timeutil.DEFAULT_TZ):
    """Return (clean_dict, errors) for a lost/found report form. Old forms (without the new campus fields) still validate."""
    errors, c = [], {}
    c["title"] = form.get("title", "").strip()
    c["description"] = form.get("description", "").strip()
    c["location"] = form.get("location", "").strip()
    c["category"] = form.get("category", "")
    c["private_details"] = form.get("private_details", "").strip() or None
    c["location_type"] = form.get("location_type", "").strip() or None
    c["building"] = form.get("building", "").strip() or None
    c["floor"] = form.get("floor", "").strip() or None
    c["room"] = form.get("room", "").strip() or None
    c["brand"] = form.get("brand", "").strip() or None
    c["color"] = (form.get("color", "").strip() or None)
    c["is_valuable"] = 1 if form.get("is_valuable") in ("1", "on", "true") else 0
    if len(c["title"]) < 3 or len(c["title"]) > 80:
        errors.append("Item name must be 3 to 80 characters.")
    if len(c["description"]) < 10 or len(c["description"]) > 1000:
        errors.append("Description must be 10 to 1000 characters.")
    if c["location_type"] and c["location_type"] not in LOCATION_TYPES:
        errors.append("Choose a valid location type.")
    if c["building"] and c["building"] not in BUILDINGS:
        errors.append("Choose a valid building.")
    if c["floor"] and c["floor"] not in FLOORS:
        errors.append("Choose a valid floor.")
    if c["room"] and len(c["room"]) > 30:
        errors.append("Room number is too long.")
    if c["brand"] and len(c["brand"]) > 40:
        errors.append("Brand must be 40 characters or fewer.")
    if c["color"]:
        match = next((x for x in COLORS if x.lower() == c["color"].lower()), None)
        if match is None:
            errors.append("Choose a colour from the list.")
        c["color"] = match
    if not c["location"] and c["location_type"]:
        c["location"] = c["location_type"]          # a chosen location type is enough on its own
    if not c["location"] or len(c["location"]) > 120:
        errors.append("Location is required (up to 120 characters).")
    if c["category"] not in CATEGORIES:
        errors.append("Choose a category.")
    if c["private_details"] and len(c["private_details"]) > 1000:
        errors.append("Private details are too long.")
    now = datetime.now(timeutil.get_tz(tzname))
    try:
        d = date.fromisoformat(form.get("event_date", ""))
        if d > now.date():
            errors.append("Date cannot be in the future.")
        c["event_date"] = d.isoformat()
    except ValueError:
        errors.append("Enter a valid date.")
    c["event_time"] = None
    raw_time = form.get("event_time", "").strip()
    if raw_time:
        try:
            t = datetime.strptime(raw_time, "%H:%M")
            c["event_time"] = t.strftime("%H:%M")
            if c.get("event_date") == now.date().isoformat() and t.time() > now.time():
                errors.append("Time cannot be in the future.")
        except ValueError:
            errors.append("Enter a valid time (HH:MM) or leave it blank.")
    return c, errors


PASSWORD_RULE = "Password must be at least 8 characters with a letter and a number."


def strong_password(pw):
    return len(pw) >= 8 and re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)
