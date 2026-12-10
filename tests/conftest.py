import io
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from werkzeug.security import generate_password_hash  # noqa: E402

import db  # noqa: E402
from app import create_app  # noqa: E402


def make_app(tmp_path, legacy, backend="off"):
    """legacy=True runs the CampusFind 2.0 workflow (administrator approves every report and claim) so the original tests still apply;
    legacy=False is the CampusFind 3.0 default (reports go live at once, the finder reviews claims)."""
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "UPLOAD_FOLDER": str(tmp_path / "up"),
                      "SECRET_KEY": "test", "CSRF_ENABLED": False, "IMAGE_BACKEND": backend})
    with app.app_context():
        if legacy:
            db.set_setting("require_report_verification", "1")
            db.set_setting("claim_mode", "admin")
        db.get_db().execute("INSERT INTO users (name, usn, email, department, semester, password_hash, role) VALUES (?,?,?,?,?,?,?)",
                            ("Admin", "ADMIN001", "admin@t.com", "Computer Science & Engineering", 1, generate_password_hash("Admin@123"), "admin"))
        db.get_db().commit()
    return app


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, legacy=True)


@pytest.fixture
def client(app):
    return app.test_client()


def signup(client, name="Asha Rao", usn="1CR25AI101", email="asha@t.com", pw="Secret123", **over):
    data = {"name": name, "usn": usn, "email": email, "department": "Computer Science & Engineering", "semester": "3",
            "password": pw, "confirm": pw}
    data.update(over)
    return client.post("/register", data=data, follow_redirects=True)


def login(client, ident, pw):
    return client.post("/login", data={"identifier": ident, "password": pw}, follow_redirects=True)


def admin_verify(client, kind, item_id, action="approve"):
    """Approve (or reject) a report as the administrator, using a separate client so the caller's login is untouched."""
    admin = client.application.test_client()
    login(admin, "admin@t.com", "Admin@123")
    return admin.post(f"/admin/reports/{kind}/{item_id}/{action}", follow_redirects=True)


def _last_id(client, kind):
    with client.application.app_context():
        return db.get_db().execute(f"SELECT MAX(id) FROM {db.TABLE[kind]}").fetchone()[0]


def report(client, kind="lost", verify=True, **over):
    """Submit a report. By default the administrator approves it straight away (set verify=False to leave it pending)."""
    data = {"title": "Black leather wallet", "description": "Small black leather wallet with cards inside.", "category": "Wallets",
            "location": "Library", "event_date": date.today().isoformat(), "private_details": "Metro pass inside"}
    data.update(over)
    resp = client.post(f"/report/{kind}", data=data, follow_redirects=True)
    if verify and b"Report submitted" in resp.data:
        admin_verify(client, kind, _last_id(client, kind))
    return resp


def two_users(client):
    """Ravi (found reporter) and Asha (lost reporter) with matching wallet reports; returns with Asha logged in."""
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    report(client, "found", title="Black wallet", description="Black leather wallet found by the library entrance",
           location="Library entrance", private_details="Bank card from Canara")
    client.get("/logout")
    signup(client)
    report(client, "lost")


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


# ---------------- helpers for the CampusFind 3.0 tests ----------------
def png(rgb=(20, 20, 20), bg=(240, 240, 240), shape="rect", off=0):
    """A small generated test photo (a coloured shape on a plain background) as PNG bytes."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (300, 220), bg)
    d = ImageDraw.Draw(im)
    if shape == "rect":
        d.rounded_rectangle((60 + off, 70, 240 + off, 160), 14, fill=rgb)
    elif shape == "tall":
        d.rounded_rectangle((120 + off, 20, 180 + off, 200), 10, fill=rgb)
    else:
        d.ellipse((90 + off, 50, 210 + off, 170), fill=rgb)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def app3(tmp_path):
    """CampusFind 3.0 defaults (reports go live at once, the finder reviews claims) with the basic image backend."""
    return make_app(tmp_path, legacy=False, backend="basic")


def user(app, name="Asha Rao", usn="1CR25AI101", email="asha@t.com", **over):
    """A fresh test client already registered and logged in as this person."""
    c = app.test_client()
    signup(c, name, usn, email, **over)
    return c


def admin(app):
    c = app.test_client()
    login(c, "admin@t.com", "Admin@123")
    return c


def post_report(client, kind="lost", photos=None, **over):
    data = {"title": "Black leather wallet", "description": "Small black leather wallet with cards inside.", "category": "Wallets", "location": "Library",
            "event_date": date.today().isoformat(), "private_details": "Metro pass inside"}
    data.update(over)
    if photos:
        data["images"] = [(io.BytesIO(p), f"p{i}.png") for i, p in enumerate(photos)]
    return client.post(f"/report/{kind}", data=data, content_type="multipart/form-data", follow_redirects=True)


def rows(app, sql, *args):
    with app.app_context():
        return [dict(r) for r in db.get_db().execute(sql, args).fetchall()]


def one(app, sql, *args):
    r = rows(app, sql, *args)
    return r[0] if r else None
