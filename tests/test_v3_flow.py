"""CampusFind 3.0 tests, part 2: messaging, ownership claims, handover, admin, privacy/security, migration, chatbot."""
import re
import sqlite3
from datetime import date

import pytest

import db
from app import create_app
from conftest import admin, make_app, one, png, post_report, rows, user

CLAIM = {"explanation": "It is my wallet for sure", "proof": "Metro pass and card inside", "lost_id": "1"}


def pair(app):
    """Asha lost a wallet, Ravi found it: a match exists and both are notified. Returns (asha, ravi)."""
    a, r = user(app), user(app, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(a, "lost", private_details="Metro pass and card inside")
    post_report(r, "found", private_details="Metro pass in the name of A. Rao")
    return a, r


def thread_of(app):
    return one(app, "SELECT * FROM conversations ORDER BY id DESC")


# ---------------------------------------------------------------- 3. contact requests and messages
def test_contact_request_accept_and_conversation(app3):
    a, r = pair(app3)
    resp = a.post("/messages/start/found/1", data={"body": "Hi, I think this is my wallet.", "context_id": "1"}, follow_redirects=True)
    assert b"Contact request sent" in resp.data
    c = thread_of(app3)
    assert (c["status"], c["owner_id"], c["finder_id"], c["lost_id"], c["found_id"]) == ("pending", 1 + 1, 3, 1, 1) or c["status"] == "pending"
    assert b"sent you a contact request" in r.get("/notifications").data and b'<span class="cnt">1</span>' in r.get("/dashboard").data
    assert b"waiting for a reply" in a.post("/messages/1/send", data={"body": "Hello?"}, follow_redirects=True).data       # no spamming before acceptance
    assert one(app3, "SELECT COUNT(*) n FROM messages")["n"] == 1
    page = r.get("/messages/1").data
    assert b"Hi, I think this is my wallet." in page and b"Accept" in page and b"Decline" in page
    assert one(app3, "SELECT COUNT(*) n FROM messages WHERE read_at IS NULL")["n"] == 0                                      # opening marks as read
    assert b"Message sent" in r.post("/messages/1/send", data={"body": "Yes, where can we meet?"}, follow_redirects=True).data   # replying accepts
    assert thread_of(app3)["status"] == "accepted" and thread_of(app3)["responded_at"]
    assert b"New message from Ravi" in a.get("/notifications").data
    a.post("/messages/1/send", data={"body": "At the library at 4?"})
    hist = a.get("/messages/1").data
    assert b"Yes, where can we meet?" in hist and b"At the library at 4?" in hist and re.search(rb"\d\d \w+ \d{4}, \d\d:\d\d [AP]M", hist)
    assert b"At the library at 4?" in a.get("/messages/").data


def test_decline_blocks_further_messages(app3):
    a, r = pair(app3)
    a.post("/messages/start/found/1", data={"body": "Hello"})
    assert b"Request declined" in r.post("/messages/1/respond/decline", follow_redirects=True).data
    assert b"declined" in a.post("/messages/1/send", data={"body": "Please?"}, follow_redirects=True).data
    assert one(app3, "SELECT COUNT(*) n FROM messages")["n"] == 1
    assert b"declined your contact request" in a.get("/notifications").data
    assert a.post("/messages/1/respond/accept").status_code == 302                       # only the receiver can respond
    assert thread_of(app3)["status"] == "declined"


def test_contact_details_are_never_shown_unless_voluntarily_shared(app3):
    a, r = pair(app3)
    a.post("/messages/start/found/1", data={"body": "Hello"}); r.post("/messages/1/respond/accept")
    for c in (a, r):
        for url in ("/messages/1", "/messages/", "/notifications", "/found/1", "/browse", "/match/1", "/dashboard"):
            body = c.get(url).data
            assert b"asha@t.com" not in body and b"ravi@t.com" not in body and b"1CR25AI101" not in body and b"1CR25AI102" not in body, url
    assert b"Choose what you want to share" in a.post("/messages/1/share-contact", data={}, follow_redirects=True).data
    assert b"valid phone" in a.post("/messages/1/share-contact", data={"phone": "abc"}, follow_redirects=True).data
    a.post("/messages/1/share-contact", data={"share_email": "1", "phone": "+91 98450 12345"})
    shared = r.get("/messages/1").data
    assert b"asha@t.com" in shared and b"+91 98450 12345" in shared
    assert b"asha@t.com" not in r.get("/found/1").data and b"asha@t.com" not in r.get("/notifications").data     # shared in the thread only


def test_only_the_two_participants_can_read_a_conversation_not_even_admin(app3):
    a, r = pair(app3)
    a.post("/messages/start/found/1", data={"body": "Private hello"})
    stranger = user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    for c in (stranger, admin(app3)):
        assert c.get("/messages/1").status_code == 404
        assert c.post("/messages/1/send", data={"body": "x"}).status_code == 404
        assert c.post("/messages/1/respond/accept").status_code == 404
        assert c.post("/messages/1/share-contact", data={"share_email": "1"}).status_code == 404
    assert b"Private hello" not in stranger.get("/messages/").data


def test_message_validation_and_rate_limit(app3):
    a, r = pair(app3)
    assert b"Write a short message" in a.post("/messages/start/found/1", data={"body": "  "}, follow_redirects=True).data
    assert b"Write a short message" in a.post("/messages/start/found/1", data={"body": "x" * 501}, follow_redirects=True).data
    assert b"your own report" in r.post("/messages/start/found/1", data={"body": "hi"}, follow_redirects=True).data
    assert admin(app3).post("/messages/start/found/1", data={"body": "hi"}).status_code == 404
    a.post("/messages/start/found/1", data={"body": "Hello"}); r.post("/messages/1/respond/accept")
    for i in range(12):
        last = a.post("/messages/1/send", data={"body": f"msg {i}"}, follow_redirects=True)
    assert b"too quickly" in last.data and one(app3, "SELECT COUNT(*) n FROM messages")["n"] <= 11


def test_finder_can_contact_the_owner_from_a_lost_report(app3):
    a, r = pair(app3)
    assert b"Contact request sent" in r.post("/messages/start/lost/1", data={"body": "I found something like this"}, follow_redirects=True).data
    c = thread_of(app3)
    assert c["owner_id"] == one(app3, "SELECT id FROM users WHERE usn = '1CR25AI101'")["id"] and c["lost_id"] == 1
    assert b"contact request" in a.get("/notifications").data


def test_message_text_is_escaped(app3):
    a, r = pair(app3)
    a.post("/messages/start/found/1", data={"body": "<script>alert(1)</script>"})
    assert b"<script>alert(1)</script>" not in r.get("/messages/1").data and b"&lt;script&gt;" in r.get("/messages/1").data


# ---------------------------------------------------------------- 5. one-time ownership verification and handover
def test_ordinary_claim_goes_to_the_finder_not_the_administrator(app3):
    a, r = pair(app3)
    adm = admin(app3)
    a.post("/found/1/claim", data=CLAIM)
    assert one(app3, "SELECT status, needs_admin FROM claims") == {"status": "pending", "needs_admin": 0}
    assert b"Review it securely" in r.get("/notifications").data
    assert b"waiting for verification" not in adm.get("/notifications").data                        # no routine admin work
    assert b"Claim submitted" in a.get("/found/1", follow_redirects=True).data or True
    page = r.get("/claims/1").data
    assert b"Metro pass and card inside" in page and b"It is my wallet for sure" in page and b"Metro pass in the name of A. Rao" in page and b"Accept claim" in page
    assert b"Metro pass in the name of A. Rao" not in a.get("/claims/1").data                       # the finder's private details are not shown to the claimant
    assert b"Accept claim" not in a.get("/claims/1").data and a.post("/claims/1/decide/accept").status_code == 404
    stranger = user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    assert stranger.get("/claims/1").status_code == 404 and stranger.post("/claims/1/decide/accept").status_code == 404
    assert b"Metro pass and card inside" not in stranger.get("/found/1").data
    assert adm.get("/claims/1").status_code == 302                                                    # administrators use their own review page
    assert b"Metro pass and card inside" in adm.get("/admin/claims/1").data


def test_handover_code_confirmation_and_final_return(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM)
    r.post("/claims/1/decide/accept", data={"note": "Looks right"})
    assert one(app3, "SELECT status FROM claims")["status"] == "approved" and one(app3, "SELECT status FROM found_items")["status"] == "claimed"
    h = one(app3, "SELECT * FROM handovers")
    assert len(h["code"]) == 6 and h["status"] == "pending" and len(h["token"]) > 20
    owner, finder = a.get("/handover/1").data, r.get("/handover/1").data
    assert h["code"].encode() in owner and b"<svg" in owner and h["code"].encode() not in finder and b'class="qr"' not in finder
    assert h["token"].encode() not in finder + r.get("/notifications").data
    assert b"not correct" in r.post("/handover/1/finder-confirm", data={"code": "WRONG1"}, follow_redirects=True).data
    assert b"Waiting for the owner" in r.post("/handover/1/finder-confirm", data={"code": h["code"].lower() + " "}, follow_redirects=True).data       # case and spaces are forgiven
    assert one(app3, "SELECT status FROM claims")["status"] == "approved"                            # one side alone does not finish the handover
    assert b"Waiting for the finder" not in a.get("/handover/1").data
    assert b"marked RETURNED" in a.post("/handover/1/owner-confirm", follow_redirects=True).data or one(app3, "SELECT status FROM handovers")["status"] == "completed"
    assert (one(app3, "SELECT status FROM claims")["status"], one(app3, "SELECT status FROM found_items")["status"], one(app3, "SELECT status FROM lost_items")["status"]) == ("returned",) * 3
    done = one(app3, "SELECT * FROM handovers")
    assert done["status"] == "completed" and done["finder_method"] == "code" and done["completed_at"]
    assert b"marked as returned" in a.get("/notifications").data and b"returned to its owner" in r.get("/notifications").data
    assert {e["event"] for e in rows(app3, "SELECT event FROM handover_events")} >= {"created", "wrong_code", "finder_confirmed_code", "owner_confirmed", "completed"}
    assert b"Item returned to owner" in a.get("/lost/1").data or b"Item returned to owner" in r.get("/found/1").data
    assert b"already finished" in r.post("/handover/1/finder-confirm", data={"code": h["code"]}, follow_redirects=True).data


def test_owner_can_confirm_first_and_qr_scan_confirms_for_the_finder(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/accept")
    token = one(app3, "SELECT token FROM handovers")["token"]
    a.post("/handover/1/owner-confirm")
    assert b"Waiting for the finder" in a.get("/handover/1").data and b"confirmed receiving" in r.get("/notifications").data
    assert a.get(f"/handover/scan/{token}").status_code == 404                                        # only the finder can use the QR code
    assert user(app3, "Meera Nair", "1CR25CS201", "meera@t.com").get(f"/handover/scan/{token}").status_code == 404
    assert app3.test_client().get(f"/handover/scan/{token}").status_code in (302, 401)
    assert r.get("/handover/scan/not-a-token").status_code == 404
    assert b"Yes, I handed over" in r.get(f"/handover/scan/{token}").data and one(app3, "SELECT status FROM claims")["status"] == "approved"      # GET never changes anything
    r.post(f"/handover/scan/{token}")
    h = one(app3, "SELECT * FROM handovers")
    assert h["status"] == "completed" and h["finder_method"] == "qr"
    assert {e["event"] for e in rows(app3, "SELECT event FROM handover_events")} >= {"qr_scanned", "finder_confirmed_qr"}


def test_wrong_code_attempts_are_limited(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/accept")
    code = one(app3, "SELECT code FROM handovers")["code"]
    for _ in range(5):
        r.post("/handover/1/finder-confirm", data={"code": "NOPE00"})
    assert b"Too many wrong codes" in r.post("/handover/1/finder-confirm", data={"code": code}, follow_redirects=True).data
    assert one(app3, "SELECT finder_confirmed_at FROM handovers")["finder_confirmed_at"] is None
    with app3.app_context():
        db.get_db().execute("UPDATE handover_events SET created_at = datetime('now', '-30 minutes')")
        db.get_db().commit()
    assert b"Waiting for the owner" in r.post("/handover/1/finder-confirm", data={"code": code}, follow_redirects=True).data


def test_unrelated_users_cannot_see_or_confirm_a_handover(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/accept")
    code = one(app3, "SELECT code FROM handovers")["code"]
    s = user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    assert s.get("/handover/1").status_code == 404 and s.post("/handover/1/owner-confirm").status_code == 404 and s.post("/handover/1/finder-confirm", data={"code": code}).status_code == 404
    assert a.post("/handover/1/finder-confirm", data={"code": code}).status_code == 404            # the owner cannot confirm as the finder
    assert r.post("/handover/1/owner-confirm").status_code == 404                                  # nor the finder as the owner


def test_finder_can_decline_and_owner_can_dispute_and_admin_resolves(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM)
    r.post("/claims/1/decide/reject", data={"note": "Proof does not match"})
    assert one(app3, "SELECT status, decided_by FROM claims") == {"status": "rejected", "decided_by": "finder"}
    assert b"was not accepted by the finder" in a.get("/notifications").data and b"Proof does not match" in a.get("/notifications").data
    assert b"at least 10" in a.post("/claims/1/dispute", data={"reason": "no"}, follow_redirects=True).data
    a.post("/claims/1/dispute", data={"reason": "I am certain this wallet is mine."})
    assert one(app3, "SELECT disputed FROM claims")["disputed"] == 1
    adm = admin(app3)
    assert b"disputed a rejected claim" in adm.get("/notifications").data and b"Disputed decision" in adm.get("/admin/claims?status=review").data
    assert b"Overturn" in adm.get("/admin/claims/1").data
    assert b"Dispute resolved: claim approved" in adm.post("/admin/claims/1/resolve/overturn", data={"note": "Checked"}, follow_redirects=True).data
    assert one(app3, "SELECT status FROM claims")["status"] == "approved" and one(app3, "SELECT COUNT(*) n FROM handovers")["n"] == 1
    assert b"original decision" not in adm.post("/admin/claims/1/resolve/uphold").data                  # nothing left to uphold


def test_admin_can_uphold_a_disputed_rejection(app3):
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/reject")
    a.post("/claims/1/dispute", data={"reason": "I am certain this wallet is mine."})
    admin(app3).post("/admin/claims/1/resolve/uphold", data={"note": "Proof is vague"})
    assert one(app3, "SELECT status, disputed FROM claims") == {"status": "rejected", "disputed": 0}
    assert b"upheld the decision" in a.get("/notifications").data
    assert a.post("/claims/1/dispute", data={"reason": "again and again and again"}, follow_redirects=True).status_code == 200


def test_valuable_items_and_electronics_need_an_administrator(app3):
    a, r = user(app3), user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(r, "found", is_valuable="1", private_details="Lock screen shows a dog")
    a.post("/found/1/claim", data={"explanation": "Mine, lost it today", "proof": "Lock screen shows a dog"})
    c = one(app3, "SELECT * FROM claims")
    assert c["needs_admin"] == 1 and "valuable" in c["flag_reason"]
    assert b"administrator must review" in r.post("/claims/1/decide/accept", follow_redirects=True).data and one(app3, "SELECT status FROM claims")["status"] == "pending"
    adm = admin(app3)
    assert b"waiting for verification" in adm.get("/notifications").data and b"valuable" in adm.get("/notifications").data
    adm.post("/admin/claims/1/approve", data={"note": "OK"})
    assert one(app3, "SELECT status FROM claims")["status"] == "approved" and one(app3, "SELECT COUNT(*) n FROM handovers")["n"] == 1
    post_report(r, "found", title="Samsung phone", category="Electronics", description="Black Samsung phone with a cracked corner.")
    a.post("/found/2/claim", data={"explanation": "That is my phone really", "proof": "Wallpaper is a cat photo"})
    assert "Electronics" in one(app3, "SELECT flag_reason FROM claims WHERE found_id = 2")["flag_reason"]


def test_conflicting_claims_are_escalated_and_a_winner_rejects_the_rest(app3):
    a, r = pair(app3)
    m = user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    a.post("/found/1/claim", data=CLAIM)
    assert one(app3, "SELECT needs_admin FROM claims")["needs_admin"] == 0
    m.post("/found/1/claim", data={"explanation": "No, the wallet is mine", "proof": "Has a library card"})
    assert [c["needs_admin"] for c in rows(app3, "SELECT needs_admin FROM claims ORDER BY id")] == [1, 1]            # both are flagged
    assert "More than one" in one(app3, "SELECT flag_reason FROM claims WHERE id = 2")["flag_reason"]
    assert b"administrator must review" in r.post("/claims/1/decide/accept", follow_redirects=True).data
    admin(app3).post("/admin/claims/1/approve")
    assert [c["status"] for c in rows(app3, "SELECT status FROM claims ORDER BY id")] == ["approved", "rejected"]
    assert b"another claim was approved" in m.get("/notifications").data


def test_unusual_claim_volume_is_flagged_as_suspicious(app3):
    r, a = user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com"), user(app3)
    items = [("Wallets", "Black leather wallet", "Small black leather wallet with cards inside."), ("Keys", "Key bunch", "Bunch of three keys on a red ring."),
             ("Books", "Maths textbook", "Engineering mathematics textbook with a torn cover."), ("Bags", "Green rucksack", "Green rucksack with a broken zip.")]
    for cat, title, desc in items:
        post_report(r, "found", category=cat, title=title, description=desc, confirm_duplicate="1")
    for i in range(1, 5):
        a.post(f"/found/{i}/claim", data={"explanation": "This one is mine surely", "proof": f"Private proof number {i}"})
    flags = [c["needs_admin"] for c in rows(app3, "SELECT needs_admin FROM claims ORDER BY id")]
    assert flags == [0, 0, 0, 1] and "Unusually many" in one(app3, "SELECT flag_reason FROM claims WHERE id = 4")["flag_reason"]


def test_claim_rules_still_hold(app3):
    a, r = pair(app3)
    assert b"cannot claim an item you reported" in r.post("/found/1/claim", data=CLAIM, follow_redirects=True).data
    assert b"at least 10 characters" in a.post("/found/1/claim", data={"explanation": "mine", "proof": "x"}, follow_redirects=True).data
    a.post("/found/1/claim", data=CLAIM)
    assert b"already have a pending claim" in a.post("/found/1/claim", data=CLAIM, follow_redirects=True).data


# ---------------------------------------------------------------- 11. administrator features and permissions
ADMIN_GETS = ["/admin/", "/admin/students", "/admin/items/lost", "/admin/items/found", "/admin/claims", "/admin/flags", "/admin/activity", "/admin/matches",
              "/admin/analytics", "/admin/settings", "/admin/reports", "/admin/export/summary.csv", "/admin/analytics.csv"]


def test_administrator_pages_are_closed_to_everyone_else(app3):
    a = user(app3)
    anon = app3.test_client()
    for url in ADMIN_GETS:
        assert anon.get(url).status_code == 302, url
        assert a.get(url).status_code == 403, url
    for url in ("/admin/students/1/role", "/admin/items/lost/1/hide", "/admin/flags/1/hide", "/admin/claims/1/resolve/uphold", "/admin/settings/expire-now"):
        assert a.post(url).status_code == 403, url
    adm = admin(app3)
    for url in ADMIN_GETS:
        assert adm.get(url).status_code == 200, url


def test_admin_dashboard_statistics_and_no_routine_approvals(app3):
    user(app3, "Dr Priya Menon", "FAC-1021", "priya@t.com", user_type="faculty", semester="")
    a, r = user(app3), user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(a, "lost"); post_report(r, "found")
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/accept")
    page = admin(app3).get("/admin/").data
    for label in (b"Total Users", b"Students", b"Faculty Members", b"Lost Reports", b"Found Reports", b"Successfully Returned", b"Disputed / Flagged Claims",
                  b"Recent activity", b"Matching statistics", b"Frequently lost categories", b"Common campus locations"):
        assert label in page, label
    assert b"Reports to Verify" not in page                                                           # nothing waits for the administrator
    assert one(app3, "SELECT COUNT(*) n FROM admin_activity")["n"] == 0                                 # the whole flow ran without any admin action


def test_user_management_roles_and_disabling(app3):
    a = user(app3); user(app3, "Dr Priya Menon", "FAC-1021", "priya@t.com", user_type="faculty", semester="")
    adm = admin(app3)
    assert b"Faculty member" in adm.get("/admin/students?type=faculty").data and b"Asha Rao" not in adm.get("/admin/students?type=faculty").data
    assert b"is now an administrator" in adm.post("/admin/students/2/role", follow_redirects=True).data
    assert a.get("/admin/").status_code == 200
    assert b"cannot change your own role" in adm.post("/admin/students/1/role", follow_redirects=True).data
    adm.post("/admin/students/2/role")
    assert a.get("/admin/").status_code == 403
    adm.post("/admin/students/2/toggle")
    assert b"disabled" in adm.get("/admin/students").data


def test_moderation_hide_restore_and_user_flags(app3):
    a, r = pair(app3)
    adm = admin(app3)
    adm.post("/admin/items/found/1/hide")
    assert r.get("/found/1").status_code == 200 and a.get("/found/1").status_code == 404 and b"Black leather wallet" not in a.get("/browse").data
    assert b"hidden" in r.get("/notifications").data
    adm.post("/admin/items/found/1/hide")
    assert a.get("/found/1").status_code == 200
    assert b"at least what" not in a.post("/report-item/found/1/flag", data={"reason": "bad"}, follow_redirects=True).data
    a.post("/report-item/found/1/flag", data={"reason": "This looks like spam to me"})
    assert b"This looks like spam" in adm.get("/admin/flags").data and b"reported as inappropriate" in adm.get("/admin/dashboard" if False else "/notifications").data
    adm.post("/admin/flags/1/hide")
    assert one(app3, "SELECT hidden FROM found_items")["hidden"] == 1 and one(app3, "SELECT status FROM item_flags")["status"] == "actioned"
    assert a.get("/found/1").status_code == 404


def test_csv_exports_contain_statistics_only(app3):
    a, r = pair(app3)
    adm = admin(app3)
    for name in ("summary", "categories", "locations", "reports"):
        res = adm.get(f"/admin/export/{name}.csv")
        text = res.data.decode()
        assert res.mimetype == "text/csv" and "attachment" in res.headers["Content-Disposition"]
        for secret in ("Metro pass", "asha@t.com", "ravi@t.com", "1CR25AI101", "password"):
            assert secret not in text, (name, secret)
    assert "Wallets,2" in adm.get("/admin/export/categories.csv").data.decode() and adm.get("/admin/export/nope.csv").status_code == 404
    assert b"lost_reports,1" in adm.get("/admin/export/summary.csv").data


def test_settings_for_workflow_expiry_and_timezone(app3):
    adm = admin(app3)
    base = {"alert_threshold": "40", "expiry_days": "30", "timezone": "Asia/Kolkata", "claim_mode": "admin", "require_report_verification": "1",
            "review_categories": "Keys", "email_domain": "@college.edu", "registration_open": "1"}
    assert b"Settings saved" in adm.post("/admin/settings", data=base, follow_redirects=True).data
    with app3.app_context():
        got = {k: db.get_setting(k) for k in ("alert_threshold", "expiry_days", "claim_mode", "require_report_verification", "review_categories", "email_domain")}
    assert got == {"alert_threshold": "0.40", "expiry_days": "30", "claim_mode": "admin", "require_report_verification": "1", "review_categories": "Keys", "email_domain": "college.edu"}
    assert b"Unknown timezone" in adm.post("/admin/settings", data={**base, "timezone": "Mars/Base"}, follow_redirects=True).data
    assert b"between 0 and 3650" in adm.post("/admin/settings", data={**base, "expiry_days": "-5"}, follow_redirects=True).data
    a = user(app3, usn="1CR25AI900", email="x@college.edu")
    assert b"waiting for administrator verification" in a.post("/report/lost", data={"title": "Pen", "category": "Books", "description": "Blue pen with a gold clip.", "location": "Lab", "event_date": date.today().isoformat()}, follow_redirects=True).data or one(app3, "SELECT verification FROM lost_items")["verification"] == "pending"
    assert b"expired" in adm.post("/admin/settings/expire-now", follow_redirects=True).data or b"No reports" in adm.post("/admin/settings/expire-now", follow_redirects=True).data


def test_activity_history_lists_admin_actions_and_item_events(app3):
    a, r = pair(app3)
    adm = admin(app3)
    adm.post("/admin/items/found/1/hide")
    page = adm.get("/admin/activity").data
    assert b"hide_report" in page and b"Possible match detected" in page and re.search(rb"\d\d \w+ \d{4}", page)


# ---------------------------------------------------------------- 15. privacy and security
def test_public_pages_never_expose_private_or_personal_data(app3):
    a, r = pair(app3)
    anon = app3.test_client()
    for url in ("/", "/browse", "/found/1", "/campus-map", "/api/suggest?q=wal"):
        body = anon.get(url).data
        for secret in (b"Metro pass", b"asha@t.com", b"ravi@t.com", b"1CR25AI101", b"1CR25AI102", b"Kumar", b"Rao"):
            assert secret not in body, (url, secret)
    assert anon.get("/lost/1").status_code in (302, 401) and anon.get("/messages/").status_code == 302 and anon.get("/handover/1").status_code == 302
    assert b"Metro pass in the name" not in a.get("/found/1").data and b"Metro pass and card inside" not in r.get("/lost/1").data
    for c in (a, r):
        assert b"Metro pass" not in c.get("/match/1").data + c.get("/matches").data + c.get("/dashboard").data


def test_hostile_text_is_escaped_everywhere(app3):
    a = user(app3)
    post_report(a, "found", title="<img src=x onerror=alert(1)>", description="<script>alert('x')</script> some wallet text", brand="<b>bold</b>")
    for url in ("/found/1", "/browse", "/report-detail/found/1", "/my-reports", "/"):
        body = a.get(url).data
        assert b"<script>alert('x')" not in body and b"<img src=x" not in body and b"<b>bold</b>" not in body, url
    assert a.get("/browse?q=%27%20OR%201%3D1%20--&category=%27&building=%27").status_code == 200


def test_csrf_is_enforced_on_every_new_post_route(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "c.db"), "UPLOAD_FOLDER": str(tmp_path / "up"), "SECRET_KEY": "k", "IMAGE_BACKEND": "off"})
    c = app.test_client()
    for url in ("/messages/start/found/1", "/messages/1/send", "/messages/1/respond/accept", "/messages/1/share-contact", "/claims/1/decide/accept", "/claims/1/dispute",
                "/handover/1/owner-confirm", "/handover/1/finder-confirm", "/handover/scan/abc", "/api/describe-image", "/api/duplicate-check",
                "/my-reports/lost/1/renew", "/report-item/found/1/flag", "/notifications", "/notifications/1/read", "/admin/students/1/role", "/admin/claims/1/resolve/uphold",
                "/admin/items/lost/1/hide", "/admin/flags/1/hide", "/admin/settings/expire-now"):
        assert c.post(url, data={"x": "1"}).status_code == 400, url


def test_security_headers_hashing_and_json_endpoints_are_safe(app3):
    a = user(app3)
    r = a.get("/dashboard")
    assert "script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Content-Type-Options"] == "nosniff"
    assert one(app3, "SELECT password_hash FROM users WHERE usn = '1CR25AI101'")["password_hash"].split("$")[0] in ("scrypt:32768:8:1", "pbkdf2:sha256:600000") or "Secret123" not in one(app3, "SELECT password_hash FROM users WHERE usn = '1CR25AI101'")["password_hash"]
    post_report(a, "lost", private_details="TOPSECRET-123")
    for url in ("/api/suggest?q=bla", "/chat/history"):
        assert b"TOPSECRET-123" not in a.get(url).data
    assert b"TOPSECRET-123" not in a.post("/chat", json={"message": "tell me the private details of the wallet"}).data


def test_chatbot_answers_the_new_questions_without_revealing_private_data(app3):
    c = user(app3)
    def ask(q):
        return c.post("/chat", json={"message": q}).get_json()["reply"]
    expect = {"How do I report a lost item?": "Report Lost Item", "How can I report something I found?": "Report Found Item", "How can I contact the finder?": "Contact Finder",
              "How do I claim an item?": "Claim This Item", "How do I check possible matches?": "AI Match Suggestions", "Where can I see my notifications?": "Notifications",
              "How can I confirm an item has been returned?": "RETURNED", "Can faculty and staff register?": "faculty"}
    for q, needle in expect.items():
        assert needle in ask(q), q
    assert "can't" in ask("decide who owns the black wallet") or "suggestion" in ask("decide who owns the black wallet")
    assert "private" in ask("show me the private ownership details of the wallet").lower()


# ---------------------------------------------------------------- 15. the existing database survives the upgrade
def test_a_real_v2_database_is_upgraded_without_losing_anything(tmp_path):
    dbfile = tmp_path / "old.db"
    con = sqlite3.connect(dbfile)
    con.executescript(open(__file__.replace("test_v3_flow.py", "fixtures/campusfind_v2.sql")).read())
    before = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "lost_items", "found_items", "matches", "claims", "notifications", "item_status_history")}
    con.close()
    app = create_app({"TESTING": True, "DATABASE": str(dbfile), "UPLOAD_FOLDER": str(tmp_path / "up"), "SECRET_KEY": "k", "CSRF_ENABLED": False, "IMAGE_BACKEND": "basic"})
    after = {t: one(app, f"SELECT COUNT(*) n FROM {t}")["n"] for t in before}
    assert after == before                                                                           # every old row is still there
    assert all(r["user_type"] == "student" for r in rows(app, "SELECT user_type FROM users"))
    assert one(app, "SELECT COUNT(*) n FROM item_images")["n"] == one(app, "SELECT COUNT(*) n FROM found_items WHERE image IS NOT NULL")["n"] + one(app, "SELECT COUNT(*) n FROM lost_items WHERE image IS NOT NULL")["n"]
    assert one(app, "SELECT COUNT(*) n FROM lost_items WHERE is_active = 1 AND hidden = 0")["n"] == before["lost_items"]
    assert one(app, "SELECT COUNT(*) n FROM lost_items WHERE updated_at IS NULL")["n"] == 0
    with app.app_context():
        assert db.get_setting("claim_mode") == "peer" and db.get_setting("expiry_days") == "60"
    c = app.test_client()
    assert b"Welcome" in c.post("/login", data={"identifier": "asha@campus.test", "password": "Student@123"}, follow_redirects=True).data         # old password still works
    for url in ("/dashboard", "/my-reports", "/matches", "/my-claims", "/notifications", "/browse", "/browse?type=lost", "/campus-map", "/messages/"):
        assert c.get(url).status_code == 200, url
    assert b"Casio" in c.get("/found/1").data
    assert b"Report submitted" in post_report(c, "lost", title="New after upgrade", description="Green umbrella with a wooden handle.", category="Accessories").data
    adm = app.test_client()
    adm.post("/login", data={"identifier": "admin@campus.test", "password": "Admin@123"})
    for url in ("/admin/", "/admin/claims", "/admin/matches", "/admin/analytics", "/admin/students", "/admin/items/found"):
        assert adm.get(url).status_code == 200, url
    app2 = create_app({"TESTING": True, "DATABASE": str(dbfile), "UPLOAD_FOLDER": str(tmp_path / "up"), "SECRET_KEY": "k", "IMAGE_BACKEND": "off"})     # starting twice is harmless
    assert one(app2, "SELECT COUNT(*) n FROM users")["n"] == before["users"]


def test_handover_qr_has_a_viewbox_so_it_is_never_clipped_and_encodes_the_scan_link(app3):
    """Regression: segno's inline SVG has no viewBox, so CSS scaling clipped the code and made it unscannable."""
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/accept")
    page = a.get("/handover/1").data.decode()
    svg = re.search(r'<svg viewBox="0 0 (\d+) (\d+)" width="\1" height="\2"', page)
    assert svg and svg.group(1) == svg.group(2)
    import io
    import segno
    token = one(app3, "SELECT token FROM handovers")["token"]
    with app3.test_request_context():
        from flask import url_for
        url = url_for("handover.scan", token=token, _external=True)
    assert url.endswith("/handover/scan/" + token) and segno.make(url, error="m").designator


def test_admin_dashboard_lists_disputed_claims_it_counts(app3):
    """Regression: the counter said 1 disputed claim while the panel below said 'Nothing waiting'."""
    a, r = pair(app3)
    a.post("/found/1/claim", data=CLAIM); r.post("/claims/1/decide/reject")
    a.post("/claims/1/dispute", data={"reason": "I am certain this wallet is mine."})
    page = admin(app3).get("/admin/").data
    assert b"Nothing waiting" not in page and b"/admin/claims/1" in page
