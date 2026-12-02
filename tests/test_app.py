from datetime import date, timedelta

from conftest import login, report, signup


def test_register_login_logout(client):
    assert b"Welcome to CampusFind" in signup(client).data
    client.get("/logout")
    assert b"Invalid email or password" in login(client, "asha@t.com", "wrong").data
    assert b"Logout (Asha)" in login(client, "asha@t.com", "secret1").data


def test_register_validation_and_duplicate(client):
    assert b"at least 6 characters" in signup(client, pw="123").data
    signup(client)
    client.get("/logout")
    assert b"already registered" in signup(client).data


def test_report_requires_login(client):
    r = client.get("/report/lost", follow_redirects=True)
    assert b"Please log in first" in r.data


def test_report_validation(client):
    signup(client)
    assert b"Title must be at least 3" in report(client, title="a").data
    assert b"Description must be at least 10" in report(client, description="short").data
    assert b"Choose a category" in report(client, category="Nope").data
    future = (date.today() + timedelta(days=2)).isoformat()
    assert b"cannot be in the future" in report(client, event_date=future).data
    assert b"Enter a valid date" in report(client, event_date="31-31-2026").data


def test_report_success_and_search_filters(client):
    signup(client)
    assert b"Report submitted" in report(client).data
    report(client, "found", title="Blue bottle", description="Blue steel bottle on canteen table", category="Bottle / Lunchbox", location="Canteen")
    assert b"Black leather wallet" in client.get("/items?q=wallet").data
    assert b"Blue bottle" not in client.get("/items?q=wallet").data
    assert b"Blue bottle" in client.get("/items?kind=found").data
    assert b"Black leather wallet" not in client.get("/items?kind=found").data
    assert b"Blue bottle" in client.get("/items?category=Bottle+%2F+Lunchbox").data


def test_private_details_hidden_from_public_and_strangers(client):
    signup(client)
    report(client, private_details="SECRET-MARK-123")
    assert b"SECRET-MARK-123" in client.get("/items/1").data          # owner sees it
    client.get("/logout")
    assert b"SECRET-MARK-123" not in client.get("/items/1").data      # anonymous does not
    signup(client, "Ravi", "ravi@t.com")
    assert b"SECRET-MARK-123" not in client.get("/items/1").data      # other user does not


def test_photo_upload_rejects_bad_extension(client):
    import io
    signup(client)
    data = {"title": "Wallet", "description": "Black wallet with cards", "category": "Wallet / Cards",
            "location": "Library", "event_date": date.today().isoformat(),
            "photo": (io.BytesIO(b"x"), "evil.exe")}
    r = client.post("/report/lost", data=data, content_type="multipart/form-data", follow_redirects=True)
    assert b"PNG, JPG or WEBP" in r.data


def test_matching_shown_to_owner(client):
    signup(client, "Ravi", "ravi@t.com")
    report(client, "found", title="Black wallet", description="Black leather wallet found by library entrance",
           location="Library entrance")
    client.get("/logout")
    signup(client)
    report(client, "lost")  # item 2
    page = client.get("/items/2").data
    assert b"Possible matches" in page and b"Similarity" in page


def test_full_claim_workflow(client):
    signup(client, "Ravi", "ravi@t.com")
    report(client, "found", private_details="Has a metro pass")          # item 1
    client.get("/logout")
    signup(client)
    r = client.post("/items/1/claim", data={"proof": "x"}, follow_redirects=True)
    assert b"at least 10 characters" in r.data
    r = client.post("/items/1/claim", data={"proof": "Metro pass and a bank card inside"}, follow_redirects=True)
    assert b"Claim submitted" in r.data
    r = client.post("/items/1/claim", data={"proof": "Metro pass and a bank card inside"}, follow_redirects=True)
    assert b"pending" in r.data
    client.get("/logout")
    login(client, "admin@t.com", "adminpw")
    assert b"Metro pass and a bank card inside" in client.get("/admin").data
    client.post("/admin/claims/1/approve")
    assert b"claimed" in client.get("/items/1").data
    client.post("/admin/items/1/returned")
    page = client.get("/items/1").data
    assert b"returned" in page and b"Item returned to owner" in page


def test_cannot_claim_own_item_or_lost_item(client):
    signup(client)
    report(client, "found")
    assert b"cannot claim an item you reported" in client.post("/items/1/claim", data={"proof": "x" * 12}, follow_redirects=True).data
    report(client, "lost")
    assert b"Only open found items" in client.post("/items/2/claim", data={"proof": "x" * 12}, follow_redirects=True).data


def test_admin_access_control(client):
    assert client.get("/admin").status_code == 302                       # anonymous -> login
    signup(client)
    assert client.get("/admin").status_code == 403                       # normal user
    assert client.post("/admin/claims/1/approve").status_code == 403
    assert client.post("/admin/items/1/delete").status_code == 403


def test_missing_item_404(client):
    assert client.get("/items/999").status_code == 404
    signup(client)
    assert client.get("/report/other").status_code == 404


def test_csrf_blocks_post_without_token(tmp_path):
    import re
    from app import create_app
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "c.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": "k"})
    c = app.test_client()
    assert c.post("/register", data={"name": "Asha Rao", "email": "a@t.com", "password": "secret1"}).status_code == 400
    page = c.get("/register").data.decode()
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = c.post("/register", data={"name": "Asha Rao", "email": "a@t.com", "password": "secret1", "csrf_token": token})
    assert r.status_code == 302


def test_security_headers_present(client):
    h = client.get("/").headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in h["Content-Security-Policy"]


def test_match_alert_created_for_both_owners(client):
    signup(client, "Ravi", "ravi@t.com")
    report(client, "found", title="Black wallet", description="Black leather wallet found by library entrance",
           location="Library entrance")
    client.get("/logout")
    signup(client)
    report(client, "lost")
    assert b"Possible match" in client.get("/notifications").data
    client.get("/logout")
    login(client, "ravi@t.com", "secret1")
    assert b"Alerts (1)" in client.get("/").data
    assert b"Possible match" in client.get("/notifications").data
    client.post("/notifications")
    assert b"Alerts (" not in client.get("/").data


def test_no_alert_for_unrelated_reports(client):
    signup(client, "Ravi", "ravi@t.com")
    report(client, "found", title="Red umbrella", description="Red folding umbrella in seminar hall",
           category="Other", location="Seminar hall")
    client.get("/logout")
    signup(client)
    report(client, "lost", category="Other")
    assert b"Possible match" not in client.get("/notifications").data


def test_login_rate_limit(client):
    signup(client)
    client.get("/logout")
    for _ in range(5):
        login(client, "asha@t.com", "wrong")
    r = login(client, "asha@t.com", "secret1")
    assert r.status_code == 429 and b"Too many failed attempts" in r.data
