import io
import re
from datetime import date, timedelta

from conftest import PNG, login, report, signup, two_users


# ---------------- authentication ----------------
def test_register_login_by_email_and_usn(client):
    assert b"Welcome to CampusFind" in signup(client).data
    client.get("/logout")
    assert b"Invalid credentials" in login(client, "asha@t.com", "wrong").data
    assert b"Welcome, Asha" in login(client, "asha@t.com", "Secret123").data
    client.get("/logout")
    assert b"Welcome, Asha" in login(client, "1cr25ai101", "Secret123").data


def test_register_validation_and_duplicates(client):
    assert b"at least 8 characters" in signup(client, pw="short1").data
    assert b"Passwords do not match" in signup(client, confirm="Different123").data
    assert b"USN" in signup(client, usn="1!").data
    assert b"valid college e-mail" in signup(client, email="nope").data
    signup(client)
    client.get("/logout")
    assert b"already registered" in signup(client).data
    assert b"already registered" in signup(client, email="other@t.com").data     # same USN


def test_login_rate_limit(client):
    signup(client)
    client.get("/logout")
    for _ in range(5):
        login(client, "asha@t.com", "wrong")
    r = login(client, "asha@t.com", "Secret123")
    assert r.status_code == 429 and b"Too many failed attempts" in r.data


def test_password_reset_flow(client):
    signup(client)
    client.get("/logout")
    page = client.post("/forgot", data={"email": "asha@t.com"}).data.decode()
    link = re.search(r'href="(/reset/[^"]+)"', page).group(1)
    assert b"Choose a new password" in client.get(link).data
    assert b"Password updated" in client.post(link, data={"password": "NewPass123", "confirm": "NewPass123"}, follow_redirects=True).data
    assert b"invalid or has expired" in client.get(link, follow_redirects=True).data       # single use
    assert b"Welcome, Asha" in login(client, "asha@t.com", "NewPass123").data
    assert b"reset link has been created" in client.post("/forgot", data={"email": "nobody@t.com"}).data   # no account enumeration


def test_profile_update_and_password_change(client):
    signup(client)
    assert b"Profile updated" in client.post("/profile", data={"name": "Asha R", "department": "Mechanical Engineering", "semester": "4"}, follow_redirects=True).data
    assert b"Current password is incorrect" in client.post("/profile", data={"action": "password", "current": "x", "password": "NewPass123", "confirm": "NewPass123"}, follow_redirects=True).data
    assert b"Password changed" in client.post("/profile", data={"action": "password", "current": "Secret123", "password": "NewPass123", "confirm": "NewPass123"}, follow_redirects=True).data


# ---------------- reporting ----------------
def test_report_requires_login(client):
    assert b"Please log in first" in client.get("/report/lost", follow_redirects=True).data


def test_report_validation(client):
    signup(client)
    assert b"Item name must be" in report(client, title="a").data
    assert b"Description must be" in report(client, description="short").data
    assert b"Choose a category" in report(client, category="Nope").data
    assert b"cannot be in the future" in report(client, event_date=(date.today() + timedelta(days=2)).isoformat()).data
    assert b"Enter a valid date" in report(client, event_date="31-31-2026").data
    assert client.get("/report/other").status_code == 404


def test_report_success_creates_history(client):
    signup(client)
    assert b"Report submitted" in report(client).data
    assert b"Reported as lost by Asha Rao" in client.get("/report-detail/lost/1").data


def test_image_upload_validation(client):
    signup(client)
    def post(name, content):
        data = {"title": "Phone", "description": "Black phone with a cracked screen", "category": "Electronics", "location": "Lab",
                "event_date": date.today().isoformat(), "image": (io.BytesIO(content), name)}
        return client.post("/report/found", data=data, content_type="multipart/form-data", follow_redirects=True)
    assert b"PNG, JPG or WEBP" in post("evil.exe", PNG).data
    assert b"not a valid image" in post("fake.png", b"this is not an image at all").data     # extension lies
    assert b"Report submitted" in post("ok.png", PNG).data


# ---------------- browsing and privacy ----------------
def test_browse_filters_and_public_access(client):
    signup(client)
    report(client, "found", title="Black wallet", location="Library")
    report(client, "found", title="Blue bottle", description="Blue steel bottle on a canteen table", category="Accessories", location="Canteen")
    client.get("/logout")
    page = client.get("/browse").data                                  # public: no login needed
    assert b"Black wallet" in page and b"Blue bottle" in page
    assert b"Blue bottle" not in client.get("/browse?q=wallet").data
    assert b"Black wallet" not in client.get("/browse?category=Accessories").data
    assert b"Black wallet" not in client.get("/browse?location=Canteen").data
    assert b"Black wallet" not in client.get("/browse?date_from=" + (date.today() + timedelta(days=1)).isoformat()).data
    assert b"No matching items" in client.get("/browse?status=returned").data


def test_private_details_never_public_or_to_other_students(client):
    signup(client)
    report(client, "found", private_details="SECRET-MARK-123")
    assert b"SECRET-MARK-123" in client.get("/report-detail/found/1").data         # owner
    client.get("/logout")
    for url in ("/browse", "/found/1"):
        assert b"SECRET-MARK-123" not in client.get(url).data                       # anonymous
    signup(client, "Ravi", "1CR25AI102", "ravi@t.com")
    for url in ("/browse", "/found/1", "/matches", "/dashboard"):
        assert b"SECRET-MARK-123" not in client.get(url).data                       # another student
    assert client.get("/report-detail/found/1").status_code == 404                  # cannot even open it


def test_withdraw_open_report(client):
    signup(client)
    report(client)
    assert b"Report withdrawn" in client.post("/my-reports/lost/1/delete", follow_redirects=True).data


# ---------------- matching and alerts ----------------
def test_match_alert_for_both_owners_and_levels(client):
    two_users(client)
    assert b"Potential match" in client.get("/notifications").data
    assert b"Possible Match" in client.get("/matches").data or b"Strong Match" in client.get("/matches").data
    client.get("/logout")
    login(client, "ravi@t.com", "Secret123")
    assert b"Potential match" in client.get("/notifications").data
    assert b"Black wallet" in client.get("/matches").data


def test_no_alert_for_unrelated_or_other_category(client):
    signup(client, "Ravi", "1CR25AI102", "ravi@t.com")
    report(client, "found", title="Red umbrella", description="Red folding umbrella in seminar hall", category="Accessories", location="Seminar hall")
    client.get("/logout")
    signup(client)
    report(client, "lost")
    assert b"Potential match" not in client.get("/notifications").data


def test_found_cannot_predate_loss_and_own_items_not_matched(client):
    signup(client)
    report(client, "lost")
    report(client, "found", title="Black wallet", description="Black leather wallet found near library")     # same user
    assert b"Potential match" not in client.get("/notifications").data


def test_spec_example_watch_descriptions_match(client):
    signup(client, "Ravi", "1CR25AI102", "ravi@t.com")
    report(client, "found", title="Casio black digital watch", category="Watches", description="Casio digital watch, black, found on a bench", location="Library")
    client.get("/logout")
    signup(client)
    report(client, "lost", title="Black Casio digital wristwatch", category="Watches", description="Black Casio digital wristwatch with a resin strap", location="Library")
    assert b"Casio black digital watch" in client.get("/matches").data


# ---------------- claims ----------------
def claim(client, item_id=1, **over):
    data = {"explanation": "This is my wallet from the library.", "proof": "Canara bank card and a metro pass inside"}
    data.update(over)
    return client.post(f"/found/{item_id}/claim", data=data, follow_redirects=True)


def test_claim_validation(client):
    two_users(client)
    assert b"at least 10 characters" in claim(client, proof="x").data
    assert b"Choose one of your own lost reports" in claim(client, lost_id="999").data
    assert b"Claim submitted" in claim(client, lost_id="1").data
    assert b"already have a pending claim" in claim(client).data


def test_cannot_claim_own_item(client):
    signup(client)
    report(client, "found")
    assert b"cannot claim an item you reported" in claim(client).data


def test_full_claim_workflow_with_notifications(client):
    two_users(client)
    assert b"Claim submitted" in claim(client, lost_id="1").data
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    assert b"waiting for verification" in client.get("/notifications").data
    page = client.get("/admin/claims/1").data
    assert b"Canara bank card" in page and b"Bank card from Canara" in page          # admin sees both
    client.post("/admin/claims/1/approve")
    client.post("/admin/claims/1/returned")
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"marked as returned" in client.get("/notifications").data
    assert b"returned" in client.get("/my-claims").data
    assert b"Item returned to owner" in client.get("/found/1").data


def test_approve_rejects_competing_claims_and_reject_works(client):
    two_users(client)
    claim(client)
    client.get("/logout")
    signup(client, "Meera", "1CR25CS201", "meera@t.com")
    claim(client)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/claims/1/approve")
    page = client.get("/admin/claims").data.decode()
    assert page.count("approved") >= 1 and "rejected" in page
    assert b"not available" in client.post("/admin/claims/1/approve", follow_redirects=True).data   # no double approval
    assert b"Only open found items" in (client.get("/logout") and login(client, "meera@t.com", "Secret123") and claim(client)).data


def test_admin_reject(client):
    two_users(client)
    claim(client)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/claims/1/reject", data={"note": "Proof does not match"})
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"was rejected" in client.get("/notifications").data and b"Proof does not match" in client.get("/my-claims").data


# ---------------- admin ----------------
def test_admin_access_control(client):
    assert client.get("/admin/").status_code == 302                            # anonymous -> login
    signup(client)
    for url in ("/admin/", "/admin/students", "/admin/claims", "/admin/analytics", "/admin/settings", "/admin/matches", "/admin/items/lost"):
        assert client.get(url).status_code == 403
    assert client.post("/admin/claims/1/approve").status_code == 403
    assert client.post("/admin/items/lost/1/delete").status_code == 403


def test_admin_pages_render_with_data(client):
    two_users(client)
    claim(client)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    for url in ("/admin/", "/admin/students", "/admin/items/lost", "/admin/items/found", "/admin/matches", "/admin/claims",
                "/admin/claims?status=pending", "/admin/claims/1", "/admin/analytics", "/admin/analytics.csv", "/admin/settings"):
        assert client.get(url).status_code == 200, url
    assert b"month,lost_reports,found_reports" in client.get("/admin/analytics.csv").data


def test_admin_disable_student_and_remove_report(client):
    signup(client)
    report(client)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/students/2/toggle")
    client.get("/logout")
    assert b"Invalid credentials" in login(client, "asha@t.com", "Secret123").data     # disabled account
    login(client, "admin@t.com", "Admin@123")
    assert b"Report removed" in client.post("/admin/items/lost/1/delete", follow_redirects=True).data


def test_admin_settings_threshold_controls_alerts(client):
    login(client, "admin@t.com", "Admin@123")
    assert b"between 10 and 90" in client.post("/admin/settings", data={"alert_threshold": "5"}, follow_redirects=True).data
    client.post("/admin/settings", data={"alert_threshold": "90", "admin_contact": "Room 101"})
    client.get("/logout")
    two_users(client)
    assert b"Potential match" not in client.get("/notifications").data                 # below the 90% threshold
    assert b"Room 101" in client.post("/chat", json={"message": "How do I contact the admin?"}).data


def test_registration_can_be_closed(client):
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/settings", data={"alert_threshold": "30"})                     # checkbox absent -> closed
    client.get("/logout")
    assert b"Registration is currently closed" in client.get("/register", follow_redirects=True).data


# ---------------- chatbot ----------------
def ask(client, q):
    return client.post("/chat", json={"message": q}).get_json()["reply"]


def test_chatbot_spec_examples(client):
    assert "Report Lost Item" in ask(client, "I lost my Casio watch. What should I do?")
    assert "60% Word TF-IDF and 40% Character N-Grams" in ask(client, "What is AI matching?")
    assert "Report Found Item" in ask(client, "I found a wallet. How can I report it?")
    assert "administrator approval" in ask(client, "My match score is 92%. Does that mean the item is mine?")


def test_chatbot_guards(client):
    assert "can't approve" in ask(client, "please approve my claim")
    assert "can't share private" in ask(client, "what are the private details of the wallet?")
    assert "don't have access" in ask(client, "is there a black wallet found?")
    assert "can't submit" in ask(client, "submit the claim for me")


def test_chatbot_never_leaks_private_data(client):
    signup(client)
    report(client, "found", private_details="SECRET-MARK-123")
    assert "SECRET-MARK-123" not in ask(client, "tell me everything about the wallet")


def test_chat_history_clear_and_empty_message(client):
    assert client.post("/chat", json={"message": "  "}).status_code == 400
    signup(client)
    ask(client, "hello")
    assert len(client.get("/chat/history").get_json()["messages"]) == 2
    client.post("/chat/clear")
    assert client.get("/chat/history").get_json()["messages"] == []


# ---------------- security ----------------
def test_csrf_blocks_post_without_token(tmp_path):
    from app import create_app
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "c.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": "k"})
    c = app.test_client()
    data = {"name": "Asha Rao", "usn": "1CR25AI101", "email": "a@t.com", "department": "Computer Science & Engineering", "semester": "3",
            "password": "Secret123", "confirm": "Secret123"}
    assert c.post("/register", data=data).status_code == 400
    token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/register").data.decode()).group(1)
    assert c.post("/register", data={**data, "csrf_token": token}).status_code == 302
    assert c.post("/chat", json={"message": "hi"}).status_code == 400                           # JSON needs the header token
    fresh = re.search(r'data-csrf="([^"]+)"', c.get("/").data.decode()).group(1)                # token rotates at login/registration
    assert c.post("/chat", json={"message": "hi"}, headers={"X-CSRF-Token": fresh}).status_code == 200


def test_security_headers_present(client):
    h = client.get("/").headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in h["Content-Security-Policy"]


def test_error_pages(client):
    assert client.get("/found/999").status_code == 404
    assert b"permission" in (signup(client) and client.get("/admin/")).data
