import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from werkzeug.security import generate_password_hash  # noqa: E402

import db  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"),
                      "UPLOAD_FOLDER": str(tmp_path / "up"), "SECRET_KEY": "test", "CSRF_ENABLED": False})
    with app.app_context():
        db.get_db().execute("INSERT INTO users (name,email,password_hash,role) VALUES (?,?,?,?)",
                            ("Admin", "admin@t.com", generate_password_hash("adminpw"), "admin"))
        db.get_db().commit()
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def signup(client, name="Asha Rao", email="asha@t.com", pw="secret1"):
    return client.post("/register", data={"name": name, "email": email, "password": pw}, follow_redirects=True)


def login(client, email, pw):
    return client.post("/login", data={"email": email, "password": pw}, follow_redirects=True)


def report(client, kind="lost", **over):
    from datetime import date
    data = {"title": "Black leather wallet", "description": "Small black leather wallet with cards inside.",
            "category": "Wallet / Cards", "location": "Library", "event_date": date.today().isoformat(),
            "private_details": "Metro pass inside"}
    data.update(over)
    return client.post(f"/report/{kind}", data=data, follow_redirects=True)
