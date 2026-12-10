import io
import re
from datetime import date, timedelta

import db
from conftest import PNG, admin_verify, login, report, signup, two_users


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


# ---------------- dashboard feed with images, edit, lost browsing ----------------
def test_dashboard_shows_new_lost_and_found_reports_with_images(client, app):
    signup(client)
    r = client.post("/report/lost", data={"title": "Red notebook", "description": "Red spiral notebook with a blue pen", "category": "Books",
                                          "location": "Library", "event_date": date.today().isoformat(), "private_details": "LOST-SECRET-1",
                                          "image": (io.BytesIO(PNG), "nb.png")}, content_type="multipart/form-data", follow_redirects=True)
    assert b"Report submitted" in r.data
    admin_verify(client, "lost", 1)
    assert b"Red notebook" in client.get("/dashboard").data and b"/static/uploads/" in client.get("/dashboard").data
    client.get("/logout")
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    client.post("/report/found", data={"title": "Grey backpack", "description": "Grey backpack with a laptop sleeve", "category": "Bags",
                                       "location": "Canteen", "event_date": date.today().isoformat(), "private_details": "FOUND-SECRET-2",
                                       "image": (io.BytesIO(PNG), "bag.png")}, content_type="multipart/form-data", follow_redirects=True)
    admin_verify(client, "found", 1)
    page = client.get("/dashboard").data
    assert b"Red notebook" in page and b"Grey backpack" in page            # another student's lost report + own found report
    assert page.count(b"/static/uploads/") >= 2
    assert b"LOST-SECRET-1" not in page and b"FOUND-SECRET-2" not in page   # private details never reach the feed


def test_lost_detail_login_required_and_private_hidden(client):
    signup(client)
    report(client, "lost", private_details="LOST-SECRET-9")
    client.get("/logout")
    assert b"Please log in" in client.get("/lost/1", follow_redirects=True).data
    assert b"Please log in" in client.get("/browse?type=lost", follow_redirects=True).data
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    page = client.get("/lost/1").data
    assert b"Black leather wallet" in page and b"LOST-SECRET-9" not in page
    assert b"Black leather wallet" in client.get("/browse?type=lost").data


def test_i_found_it_notifies_owner_once(client):
    signup(client)
    report(client, "lost")
    client.get("/logout")
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    assert b"owner has been notified" in client.post("/lost/1/i-found-it", follow_redirects=True).data
    assert b"already been notified" in client.post("/lost/1/i-found-it", follow_redirects=True).data
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"Ravi Kumar says they may have found" in client.get("/notifications").data
    assert b"your own report" in client.post("/lost/1/i-found-it", follow_redirects=True).data


def test_edit_report_updates_image_and_rematches(client):
    two_users(client)                                       # Asha has a lost wallet; Ravi's found wallet matched it
    assert b"Report updated" in client.post("/my-reports/lost/1/edit", data={
        "title": "Navy backpack", "description": "Navy blue backpack with a white zip", "category": "Bags", "location": "Block A",
        "event_date": date.today().isoformat(), "private_details": "Name tag inside",
        "image": (io.BytesIO(PNG), "bag.png")}, content_type="multipart/form-data", follow_redirects=True).data
    assert b"Navy backpack" in client.get("/dashboard").data and b"Small black leather wallet" not in client.get("/dashboard").data
    assert b"/static/uploads/" in client.get("/report-detail/lost/1").data
    assert b"Report updated" in client.post("/my-reports/lost/1/edit", data={
        "title": "Navy backpack", "description": "Navy blue backpack with a white zip", "category": "Bags", "location": "Block A",
        "event_date": date.today().isoformat(), "remove_image": "1"}, follow_redirects=True).data
    assert b"/static/uploads/" not in client.get("/report-detail/lost/1").data
    assert b"Enter a valid date" in client.post("/my-reports/lost/1/edit", data={"title": "Navy backpack", "description": "Navy blue backpack", "category": "Bags",
                                                                                  "location": "A", "event_date": "bad"}, follow_redirects=True).data


def test_only_owner_can_edit_open_reports(client):
    signup(client)
    report(client, "lost")
    client.get("/logout")
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    assert client.get("/my-reports/lost/1/edit").status_code == 404
    assert client.post("/my-reports/lost/1/recovered").status_code == 404
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"closed as recovered" in client.post("/my-reports/lost/1/recovered", follow_redirects=True).data
    assert b"only open reports can be edited" in client.get("/my-reports/lost/1/edit", follow_redirects=True).data.lower()


def test_withdraw_deletes_uploaded_image_file(client, app):
    import os
    signup(client)
    client.post("/report/found", data={"title": "Grey bag", "description": "Grey bag with a laptop sleeve", "category": "Bags", "location": "Canteen",
                                       "event_date": date.today().isoformat(), "image": (io.BytesIO(PNG), "bag.png")}, content_type="multipart/form-data")
    folder = app.config["UPLOAD_FOLDER"]
    assert len(os.listdir(folder)) == 1
    client.post("/my-reports/found/1/delete")
    assert os.listdir(folder) == []


def test_admin_dashboard_shows_feed_and_landing_shows_latest_found(client):
    signup(client)
    report(client, "lost", title="Lost keys set")
    report(client, "found", title="Found blue folder", category="Other", description="Blue plastic folder with papers inside")
    assert b"Found blue folder" in client.get("/").data and b"Lost keys set" not in client.get("/").data      # landing: found items only
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    page = client.get("/admin/").data
    assert b"Lost keys set" in page and b"Found blue folder" in page


# ---------------- admin verification of reports and lost<->found pairs ----------------
def test_new_report_is_pending_hidden_and_not_matched(client):
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    report(client, "found", verify=False, title="Black wallet", description="Black leather wallet found by the library entrance",
           private_details="FOUND-SECRET")
    client.get("/logout")
    signup(client)
    assert b"Black wallet" not in client.get("/browse").data and b"Black wallet" not in client.get("/").data
    assert client.get("/found/1").status_code == 404                     # not even reachable by another student
    report(client, "lost", verify=False)
    assert b"Potential match" not in client.get("/notifications").data   # nothing matched while both are unverified
    mine = client.get("/my-reports").data
    assert b"pending" in mine and b"Waiting for admin" in mine
    assert b"Waiting for administrator verification" in client.get("/report-detail/lost/1").data


def test_admin_is_notified_and_approves_report_then_matching_starts(client):
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    report(client, "found", verify=False, title="Black wallet", description="Black leather wallet found by the library entrance")
    client.get("/logout")
    signup(client)
    report(client, "lost", verify=False)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    assert b"waiting for verification" in client.get("/notifications").data
    queue = client.get("/admin/reports").data
    assert b"Black wallet" in queue and b"Black leather wallet" in queue and b"Private details" in queue
    assert b"Reports to Verify" in client.get("/admin/").data
    client.post("/admin/reports/found/1/approve")
    assert b"already verified" in client.post("/admin/reports/found/1/approve", follow_redirects=True).data
    assert b"potential match alert" in client.post("/admin/reports/lost/1/approve", follow_redirects=True).data
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"was verified and is now live" in client.get("/notifications").data
    assert b"Potential match" in client.get("/notifications").data
    assert b"Black wallet" in client.get("/browse").data


def test_rejected_report_stays_hidden_and_can_be_resubmitted(client):
    signup(client)
    report(client, "found", verify=False, title="Grey bag", description="Grey bag with a laptop sleeve", category="Bags")
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/reports/found/1/reject", data={"note": "Add the exact location"})
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"Add the exact location" in client.get("/notifications").data
    assert b"Grey bag" not in client.get("/browse").data
    assert b"Add the exact location" in client.get("/my-reports").data
    assert b"sent back for administrator verification" in client.post("/my-reports/found/1/edit", data={
        "title": "Grey bag", "description": "Grey bag with a laptop sleeve", "category": "Bags", "location": "Canteen counter",
        "event_date": date.today().isoformat()}, follow_redirects=True).data
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    assert b"Grey bag" in client.get("/admin/reports").data              # back in the pending queue


def test_only_admin_can_verify_reports_and_pairs(client):
    signup(client)
    report(client, "lost", verify=False)
    assert client.get("/admin/reports").status_code == 403
    assert client.post("/admin/reports/lost/1/approve").status_code == 403
    assert client.post("/admin/matches/1/confirm").status_code == 403


def test_unverified_found_item_cannot_be_claimed(client):
    signup(client, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    report(client, "found", verify=False)
    client.get("/logout")
    signup(client)
    client.post("/found/1/claim", data={"explanation": "It is mine, I lost it", "proof": "Metro pass inside"})
    with client.application.app_context():
        assert db.get_db().execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 0


def test_admin_verifies_pair_confirm_links_lost_and_found(client):
    two_users(client)                                                    # both reports verified, matched
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    assert b"Review &amp; verify" in client.get("/admin/matches").data
    page = client.get("/admin/matches/1").data
    assert b"Metro pass inside" in page and b"Bank card from Canara" in page          # admin sees BOTH private details
    r = client.post("/admin/matches/1/confirm", data={"note": "Collect from admin office"}, follow_redirects=True)
    assert b"Pair verified" in r.data and b"Lost and found reports were matched" in r.data
    assert b"approved" in client.get("/admin/claims").data
    assert b"confirmed" in client.get("/admin/matches").data
    assert b"can no longer be reviewed" in client.post("/admin/matches/1/confirm", follow_redirects=True).data      # no double confirm
    client.post("/admin/claims/1/returned")
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")                              # lost owner
    assert b"was approved" in client.get("/notifications").data and b"marked as returned" in client.get("/notifications").data
    assert b"returned" in client.get("/my-claims").data
    client.get("/logout")
    login(client, "ravi@t.com", "Secret123")                              # finder
    assert b"owner of your found item" in client.get("/notifications").data


def test_confirm_pair_reuses_owners_pending_claim_and_rejects_rivals(client):
    two_users(client)
    claim_data = {"explanation": "It is my wallet for sure", "proof": "Metro pass inside", "lost_id": "1"}
    client.post("/found/1/claim", data=claim_data)                       # Asha's own claim
    client.get("/logout")
    signup(client, "Meera", "1CR25CS201", "meera@t.com")
    client.post("/found/1/claim", data={"explanation": "I think it is mine", "proof": "Some cards inside"})
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    client.post("/admin/matches/1/confirm")
    with client.application.app_context():
        rows = db.get_db().execute("SELECT user_id, status FROM claims ORDER BY id").fetchall()
    assert [r["status"] for r in rows] == ["approved", "rejected"]       # Asha's claim approved, no duplicate claim created


def test_dismissed_pair_hidden_from_students(client):
    two_users(client)
    client.get("/logout")
    login(client, "admin@t.com", "Admin@123")
    assert b"Pair dismissed" in client.post("/admin/matches/1/dismiss", follow_redirects=True).data
    assert b"cannot be decided" in client.get("/admin/matches/1").data
    client.get("/logout")
    login(client, "asha@t.com", "Secret123")
    assert b"Black wallet" not in client.get("/matches").data


def test_old_database_is_migrated_and_reports_stay_verified(tmp_path):
    import sqlite3
    from app import create_app
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, usn TEXT UNIQUE, email TEXT UNIQUE, department TEXT, semester INTEGER,
            password_hash TEXT, role TEXT DEFAULT 'user', is_active INTEGER DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE lost_items (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, title TEXT, category TEXT, description TEXT, image TEXT,
            event_date TEXT, location TEXT, private_details TEXT, status TEXT DEFAULT 'open', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE found_items (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, title TEXT, category TEXT, description TEXT, image TEXT,
            event_date TEXT, location TEXT, private_details TEXT, status TEXT DEFAULT 'open', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE matches (id INTEGER PRIMARY KEY AUTOINCREMENT, lost_id INTEGER, found_id INTEGER, score REAL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (lost_id, found_id));
        INSERT INTO users (name, usn, email, department, semester, password_hash) VALUES ('Old', 'U1', 'o@t.com', 'X', 1, 'x');
        INSERT INTO lost_items (user_id, title, category, description, event_date, location) VALUES (1, 'Old lost', 'Other', 'old lost thing', '2026-01-01', 'Lab');
    """)
    old.commit(); old.close()
    app = create_app({"TESTING": True, "DATABASE": path, "UPLOAD_FOLDER": str(tmp_path / "up"), "SECRET_KEY": "t", "CSRF_ENABLED": False})
    with app.app_context():
        assert db.get_db().execute("SELECT verification FROM lost_items").fetchone()[0] == "verified"
        assert db.get_db().execute("SELECT review FROM matches LIMIT 1").fetchone() is None
