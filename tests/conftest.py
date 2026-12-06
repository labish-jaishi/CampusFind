import io
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from werkzeug.security import generate_password_hash  # noqa: E402

import db  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "UPLOAD_FOLDER": str(tmp_path / "up"),
                      "SECRET_KEY": "test", "CSRF_ENABLED": False})
    with app.app_context():
        db.get_db().execute("INSERT INTO users (name, usn, email, department, semester, password_hash, role) VALUES (?,?,?,?,?,?,?)",
                            ("Admin", "ADMIN001", "admin@t.com", "Computer Science & Engineering", 1, generate_password_hash("Admin@123"), "admin"))
        db.get_db().commit()
    return app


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


def report(client, kind="lost", **over):
    data = {"title": "Black leather wallet", "description": "Small black leather wallet with cards inside.", "category": "Wallets",
            "location": "Library", "event_date": date.today().isoformat(), "private_details": "Metro pass inside"}
    data.update(over)
    return client.post(f"/report/{kind}", data=data, follow_redirects=True)


def two_users(client):
    """Ravi (found reporter) and Asha (lost reporter) with matching wallet reports; returns with Asha logged in."""
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    report(client, "found", title="Black wallet", description="Black leather wallet found by the library entrance",
           location="Library entrance", private_details="Bank card from Canara")
    client.get("/logout")
    signup(client)
    report(client, "lost")


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
