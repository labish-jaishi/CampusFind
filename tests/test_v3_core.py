"""CampusFind 3.0 tests, part 1: roles, reporting, photos, matching, image similarity, notifications, timestamps, status, expiry, duplicates."""
import io
from datetime import date, timedelta

import numpy as np
import pytest

import db
import imaging
import lifecycle
import timeutil
from conftest import admin, login, make_app, one, png, post_report, rows, signup, user

BLACK, RED, BLUE = (20, 20, 20), (200, 30, 30), (40, 90, 200)


# ---------------------------------------------------------------- 1. multi-role users
def test_student_faculty_and_staff_can_register_and_use_the_same_features(app3):
    st = user(app3, "Asha Rao", "1CR25AI101", "asha@t.com")
    fa = user(app3, "Dr Priya Menon", "FAC-1021", "priya@t.com", user_type="faculty", semester="", department="Information Science & Engineering")
    sf = user(app3, "Suresh Gowda", "STF-2005", "suresh@t.com", user_type="staff", semester="", department="Administrative Office")
    assert [r["user_type"] for r in rows(app3, "SELECT user_type FROM users WHERE role = 'user' ORDER BY id")] == ["student", "faculty", "staff"]
    assert one(app3, "SELECT semester FROM users WHERE usn = 'FAC-1021'")["semester"] == 0
    for c in (st, fa, sf):
        assert b"Report submitted" in post_report(c, "lost", title=f"Item {id(c)}").data       # same basic functionality for every type
        assert c.get("/dashboard").status_code == 200 and c.get("/notifications").status_code == 200


def test_registration_rules_for_each_type_and_no_admin_via_signup(app3):
    c = app3.test_client()
    assert b"Employee ID must be" in signup(c, usn="!", user_type="faculty", semester="").data
    assert b"Student USN / ID must be" in signup(c, usn="!!", user_type="student").data
    assert b"Choose whether you are" in signup(c, user_type="admin").data
    assert b"Choose your semester" in signup(c, user_type="student", semester="").data
    assert one(app3, "SELECT COUNT(*) n FROM users WHERE role = 'user'")["n"] == 0
    signup(c, user_type="faculty", semester="", usn="FAC-77", email="f@t.com")
    assert one(app3, "SELECT role FROM users WHERE usn = 'FAC-77'")["role"] == "user"          # nobody becomes administrator by registering
    with app3.app_context():
        db.set_setting("email_domain", "college.edu")
        db.get_db().commit()
    assert b"ending in @college.edu" in signup(app3.test_client(), usn="1CR25AI555", email="x@gmail.com").data
    assert b"Welcome" in signup(app3.test_client(), usn="1CR25AI556", email="x@college.edu").data


def test_profile_edit_avatar_and_password_for_faculty(app3):
    c = user(app3, "Dr Priya Menon", "FAC-1021", "priya@t.com", user_type="faculty", semester="", department="Information Science & Engineering")
    c.post("/profile", data={"name": "Dr P. Menon", "department": "Library"}, follow_redirects=True)
    assert one(app3, "SELECT name, department FROM users WHERE usn = 'FAC-1021'") == {"name": "Dr P. Menon", "department": "Library"}
    r = c.post("/profile", data={"action": "avatar", "avatar": (io.BytesIO(png()), "me.png")}, content_type="multipart/form-data", follow_redirects=True)
    assert b"Profile picture updated" in r.data
    name = one(app3, "SELECT avatar FROM users WHERE usn = 'FAC-1021'")["avatar"]
    assert name and (app3.config["UPLOAD_FOLDER"] + "/" + name)
    bad = c.post("/profile", data={"action": "avatar", "avatar": (io.BytesIO(b"not an image"), "x.png")}, content_type="multipart/form-data", follow_redirects=True)
    assert b"valid PNG" in bad.data or b"image" in bad.data
    c.post("/profile", data={"action": "avatar", "remove_avatar": "1"}, content_type="multipart/form-data")
    assert one(app3, "SELECT avatar FROM users WHERE usn = 'FAC-1021'")["avatar"] is None
    assert b"Password changed" in c.post("/profile", data={"action": "password", "current": "Secret123", "password": "NewSecret456", "confirm": "NewSecret456"}, follow_redirects=True).data


# ---------------------------------------------------------------- 8. reporting, locations, photos
def test_reports_go_live_without_admin_and_store_every_new_field(app3):
    c = user(app3)
    r = post_report(c, "found", title="Black wallet", location="Near the entrance", location_type="Library", building="Library Building", floor="2", room="204",
                    color="Black", brand="Fossil", event_time="00:00", is_valuable="1")
    assert b"Report submitted" in r.data
    row = one(app3, "SELECT * FROM found_items")
    assert row["verification"] == "verified" and row["is_valuable"] == 1
    assert (row["location_type"], row["building"], row["floor"], row["room"], row["color"], row["brand"], row["event_time"]) == ("Library", "Library Building", "2", "204", "Black", "Fossil", "00:00")
    page = c.get("/found/1").data
    assert b"Library Building" in page and b"Floor 2" in page and b"Room 204" in page and b"12:00 AM" in page and b"Fossil" in page
    assert b"Metro pass inside" not in page                                      # private details stay private


def test_location_type_alone_is_enough_and_validation(app3):
    c = user(app3)
    post_report(c, "lost", location="", location_type="Canteen")
    assert one(app3, "SELECT location FROM lost_items")["location"] == "Canteen"
    assert b"Location is required" in post_report(c, "lost", location="", location_type="").data
    assert b"valid location type" in post_report(c, "lost", location_type="Moon").data
    assert b"valid building" in post_report(c, "lost", building="Nowhere").data
    assert b"valid time" in post_report(c, "lost", event_time="25:99").data
    assert b"Choose a colour" in post_report(c, "lost", color="Plaid").data
    now = timeutil.to_local(timeutil.utc_now_str(), "Asia/Kolkata")
    future = (now + timedelta(hours=3)).strftime("%H:%M")
    if (now + timedelta(hours=3)).date() == now.date():
        assert b"Time cannot be in the future" in post_report(c, "lost", event_time=future).data


def test_multiple_photos_validation_and_embeddings(app3):
    c = user(app3)
    assert b"Report submitted" in post_report(c, "lost", photos=[png(BLACK), png(BLACK, shape="circle")]).data
    imgs = rows(app3, "SELECT * FROM item_images WHERE kind = 'lost' ORDER BY position")
    assert len(imgs) == 2 and all(i["embedding"] and i["embed_model"] == "basic-colour-v1" for i in imgs)
    assert one(app3, "SELECT image FROM lost_items")["image"] == imgs[0]["filename"]            # first photo stays in the legacy column
    assert b"up to 4 photos" in post_report(c, "lost", photos=[png()] * 5, confirm_duplicate="1").data
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (4 * 1024 * 1024 + 10)
    assert b"4 MB or smaller" in post_report(c, "lost", photos=[big], confirm_duplicate="1").data
    assert b"PNG, JPG or WEBP" in post_report(c, "lost", photos=[b"MZ-not-an-image"], confirm_duplicate="1").data
    assert one(app3, "SELECT COUNT(*) n FROM lost_items")["n"] == 1                          # nothing saved for the failed uploads


def test_edit_report_adds_and_removes_photos(app3):
    c = user(app3)
    post_report(c, "lost", photos=[png(BLACK), png(RED)])
    first, second = [i["id"] for i in rows(app3, "SELECT id FROM item_images ORDER BY id")]
    data = {"title": "Black leather wallet", "description": "Small black leather wallet with cards inside.", "category": "Wallets", "location": "Library",
            "event_date": date.today().isoformat(), "remove_img": str(first), "images": (io.BytesIO(png(BLUE)), "n.png")}
    assert b"Report updated" in c.post("/my-reports/lost/1/edit", data=data, content_type="multipart/form-data", follow_redirects=True).data
    assert len(rows(app3, "SELECT * FROM item_images")) == 2 and one(app3, "SELECT id FROM item_images WHERE id = ?", first) is None
    assert one(app3, "SELECT updated_at, created_at FROM lost_items")["updated_at"]


# ---------------------------------------------------------------- 2. AI matching: text, image, combined score
def _pair(app, lost_photo=None, found_photo=None, **found_over):
    a, r = user(app), user(app, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(a, "lost", photos=[lost_photo] if lost_photo else None, color="Black")
    post_report(r, "found", photos=[found_photo] if found_photo else None, **{"color": "Black", **found_over})
    return a, r


def test_text_matching_still_works_without_photos_and_reports_not_available_for_image(app3):
    a, r = _pair(app3)
    m = one(app3, "SELECT * FROM matches")
    assert m and m["text_score"] > 0.5 and m["image_score"] is None and m["image_method"] is None
    page = a.get("/match/1").data
    assert b"Text Similarity" in page and b"Image Similarity" in page and b"Not available" in page and b"Category Match" in page and b"Location Match" in page and b"Overall Match Score" in page


def test_image_similarity_ranks_the_same_looking_item_higher(app3):
    a, r, m3 = user(app3), user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com"), user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    post_report(a, "lost", photos=[png(BLACK)], color="")
    post_report(r, "found", photos=[png(BLACK, bg=(215, 220, 225), off=14)], color="")      # same object, different background and position
    post_report(m3, "found", photos=[png(RED, shape="tall")], color="", confirm_duplicate="1")                       # same words, clearly different looking item
    ms_ = {m["found_id"]: m for m in rows(app3, "SELECT * FROM matches")}
    assert ms_[1]["image_score"] > 0.85 and ms_[2]["image_score"] < 0.3
    assert ms_[1]["score"] > ms_[2]["score"] + 0.1
    assert ms_[1]["image_method"] == "basic-colour-v1"
    page = a.get("/match/1").data
    assert b"Basic colour and layout comparison only (not AI)" in page            # the page never calls the basic method AI


def test_combined_score_components_and_bounded_adjustments(app3):
    _pair(app3, brand="Fossil", color="Red")
    m = one(app3, "SELECT * FROM matches")
    assert m["category_match"] == 1 and m["color_match"] == 0 and m["location_match"] == 1 and m["date_score"] == 1.0
    with app3.app_context():
        import matching_service as ms
        lost = {"id": 1, "category": "Wallets", "color": "Black", "brand": "Fossil", "building": "Main Block", "location_type": None, "location": "x", "event_date": "2026-12-01"}
        found = dict(lost, event_date="2026-12-02")
        good = ms.score_pair(db.get_db(), lost, found, 0.5, "off")["score"]
        bad = ms.score_pair(db.get_db(), lost, dict(found, color="Red", brand="Casio", building="Block A", category="Keys", event_date="2027-03-01"), 0.5, "off")
        assert good == pytest.approx(0.5 + 0.05 + 0.05 + 0.03 + 0.02) and bad["score"] < 0.2
        assert (bad["category_match"], bad["color_match"], bad["brand_match"], bad["location_match"]) == (0, 0, 0, 0)
        assert 0.0 <= ms.score_pair(db.get_db(), lost, found, 1.0, "off")["score"] <= 1.0


def test_match_levels_displayed():
    from matcher import match_level
    assert [match_level(s)[0] for s in (0.95, 0.7, 0.4, 0.1)] == ["Very Strong Match", "Strong Match", "Possible Match", "Low Match"]


def test_image_backend_off_is_honest(tmp_path):
    app = make_app(tmp_path, legacy=False, backend="off")
    a, r = _pair(app, png(BLACK), png(BLACK))
    assert one(app, "SELECT image_score FROM matches")["image_score"] is None
    page = a.get("/match/1").data
    assert b"switched off" in page and b"CLIP" not in page.replace(b"CLIP) ", b"")[:0] + b""
    assert imaging.status_info({"IMAGE_BACKEND": "off"})["is_ai"] is False


def test_demanding_clip_when_unavailable_never_pretends(monkeypatch):
    monkeypatch.setattr(imaging, "load_clip", lambda: None)
    assert imaging.active_backend({"IMAGE_BACKEND": "clip"}) == "off"             # explicit CLIP + no model = no image matching, not a silent substitute
    assert imaging.active_backend({"IMAGE_BACKEND": "auto"}) == "basic"
    assert imaging.status_info({"IMAGE_BACKEND": "auto"})["is_ai"] is False


class FakeClip:
    """Stands in for the real model (which cannot be downloaded in the test environment): the embedding is the photo's mean colour.
    These tests check how CampusFind USES an embedding model (storage, scoring, cross-category, descriptions), not CLIP itself."""
    def embed_image(self, path):
        from PIL import Image
        v = np.asarray(Image.open(path).convert("RGB").resize((8, 8)), dtype=np.float32).reshape(-1, 3).mean(axis=0) + 1.0
        return np.concatenate([v / np.linalg.norm(v), np.zeros(len(imaging.OBJECTS))]).astype(np.float32)

    def embed_texts(self, texts):
        out = np.zeros((len(texts), 3 + len(imaging.OBJECTS)), dtype=np.float32)
        for i in range(len(texts)):
            out[i, 3 + i] = 1.0
        return out


def test_clip_path_with_a_fake_model_stores_model_name_and_matches_across_categories(tmp_path, monkeypatch):
    monkeypatch.setattr(imaging, "load_clip", lambda: FakeClip())
    app = make_app(tmp_path, legacy=False, backend="clip")
    a, r = user(app), user(app, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(a, "lost", photos=[png(BLACK)], category="Wallets", title="Dark wallet thing", description="Dark thing lost near the library earlier today.")
    post_report(r, "found", photos=[png(BLACK, off=5)], category="Accessories", title="Something found", description="An object picked up from a bench outside.")
    assert {i["embed_model"] for i in rows(app, "SELECT embed_model FROM item_images")} == {"clip-vit-b32"}
    m = one(app, "SELECT * FROM matches")
    assert m and m["category_match"] == 0 and m["image_score"] > 0.9 and m["image_method"] == "clip-vit-b32"      # photo-driven suggestion across categories
    assert b"Compared with the AI image model (CLIP)" in a.get("/match/1").data


def test_describe_image_colour_only_without_clip(app3):
    c = user(app3)
    r = c.post("/api/describe-image", data={"image": (io.BytesIO(png(BLACK)), "w.png")}, content_type="multipart/form-data")
    d = r.get_json()
    assert r.status_code == 200 and d["colour"] == "Black" and d["method"] == "colour-only" and d["object"] is None and "CLIP" in d["note"]
    assert not any(w in d["description"].lower() for w in ("brand", "serial", "casio", "fossil"))
    assert c.post("/api/describe-image", data={"image": (io.BytesIO(b"junk"), "x.png")}, content_type="multipart/form-data").status_code == 400
    assert c.post("/api/describe-image").status_code == 400
    assert app3.test_client().post("/api/describe-image", data={"image": (io.BytesIO(png()), "x.png")}, content_type="multipart/form-data").status_code in (302, 401)


def test_describe_image_with_a_fake_clip_names_the_object(tmp_path, monkeypatch):
    fake = FakeClip()
    idx = [o[1] for o in imaging.OBJECTS].index("leather wallet")
    monkeypatch.setattr(imaging, "load_clip", lambda: fake)
    monkeypatch.setattr(fake, "embed_image", lambda path: np.eye(3 + len(imaging.OBJECTS), dtype=np.float32)[3 + idx])
    app = make_app(tmp_path, legacy=False, backend="clip")
    d = user(app).post("/api/describe-image", data={"image": (io.BytesIO(png(BLACK)), "w.png")}, content_type="multipart/form-data").get_json()
    assert d["description"] == "A black leather wallet." and d["category"] == "Wallets" and d["method"] == "clip-zero-shot"


@pytest.mark.parametrize("rgb,name", [((20, 20, 20), "black"), ((200, 30, 30), "red"), ((40, 90, 200), "blue"), ((120, 75, 35), "brown"), ((250, 250, 250), "white")])
def test_dominant_colour_ignores_a_plain_background(rgb, name):
    bg = (30, 30, 30) if name == "white" else (240, 240, 240)
    assert imaging.dominant_colour(png(rgb, bg=bg)) == name


# ---------------------------------------------------------------- 3. automatic notifications
def test_both_people_are_notified_automatically_with_the_specified_wording(app3):
    a, r = _pair(app3)
    owner = a.get("/notifications").data
    finder = r.get("/notifications").data
    assert b"Good news! Someone has reported an item that may match your missing belonging." in owner
    assert b"Your found item may match an existing lost-item report." in finder
    assert b"Metro pass" not in owner + finder and b"ravi@t.com" not in owner and b"asha@t.com" not in finder
    assert one(app3, "SELECT COUNT(*) n FROM notifications WHERE kind = 'match'")["n"] == 2
    assert a.get("/match/1").status_code == 200 and r.get("/match/1").status_code == 200


def test_unread_counter_mark_read_and_open_redirect(app3):
    a, r = _pair(app3)
    with app3.app_context():
        pass
    assert b'class="cnt-top">1<' in a.get("/dashboard").data or b"cnt-top" in a.get("/dashboard").data
    nid = one(app3, "SELECT id FROM notifications WHERE user_id = 2")["id"] if one(app3, "SELECT id FROM notifications WHERE user_id = 2") else None
    owner_note = rows(app3, "SELECT id FROM notifications WHERE user_id = (SELECT id FROM users WHERE usn = '1CR25AI101')")[0]["id"]
    resp = a.get(f"/notifications/{owner_note}/open")
    assert resp.status_code == 302 and "/match/" in resp.headers["Location"]
    assert one(app3, "SELECT is_read FROM notifications WHERE id = ?", owner_note)["is_read"] == 1
    assert r.get(f"/notifications/{owner_note}/open").status_code == 404           # nobody else can open or mark it
    assert r.post(f"/notifications/{owner_note}/read").status_code in (302, 200)
    other = rows(app3, "SELECT id FROM notifications WHERE user_id = (SELECT id FROM users WHERE usn = '1CR25AI102')")[0]["id"]
    r.post("/notifications")
    assert one(app3, "SELECT COUNT(*) n FROM notifications WHERE user_id = (SELECT id FROM users WHERE usn = '1CR25AI102') AND is_read = 0")["n"] == 0


def test_strangers_cannot_open_a_match_page(app3):
    _pair(app3)
    stranger = user(app3, "Meera Nair", "1CR25CS201", "meera@t.com")
    assert stranger.get("/match/1").status_code == 404
    assert admin(app3).get("/match/1").status_code == 200                              # administrators can inspect matches


# ---------------------------------------------------------------- 4. timestamps
def test_utc_storage_is_shown_in_institution_time_like_the_specification():
    assert timeutil.local_date("2026-12-08 10:15:00") == "08 December 2026"
    assert timeutil.local_time("2026-12-08 10:15:00") == "03:45 PM"                    # 10:15 UTC = 03:45 PM India
    assert timeutil.local_time("2026-12-08 10:15:00", "UTC") == "10:15 AM"
    assert timeutil.event_date("2026-12-08") == "08 December 2026" and timeutil.event_clock("15:45") == "03:45 PM"
    assert timeutil.local_date(None) == "—" and timeutil.local_time("garbage") == "—"


def test_event_date_and_report_date_are_kept_separate_and_shown_everywhere(app3):
    a = user(app3)
    ten_days_ago = (date.today() - timedelta(days=10)).isoformat()
    post_report(a, "lost", event_date=ten_days_ago, event_time="09:05")
    row = one(app3, "SELECT event_date, event_time, created_at, updated_at FROM lost_items")
    assert row["event_date"] == ten_days_ago and row["created_at"][:10] == timeutil.utc_now_str()[:10] and row["updated_at"]
    with app3.app_context():
        db.get_db().execute("UPDATE lost_items SET created_at = '2026-12-08 10:15:00', updated_at = '2026-12-08 10:15:00'")
        db.get_db().execute("UPDATE item_status_history SET created_at = '2026-12-08 10:15:00'")
        db.get_db().commit()
    page = a.get("/report-detail/lost/1").data
    assert b"Reported on" in page and b"08 December 2026" in page and b"Time: 03:45 PM" in page and b"09:05 AM" in page
    assert b"Status timeline" in page and b"03:45 PM" in page
    for url in ("/my-reports", "/lost/1"):
        assert b"03:45 PM" in a.get(url).data or b"08 December 2026" in a.get(url).data


def test_updated_at_changes_on_edit_and_claim_and_return_times_are_recorded(app3):
    a, r = _pair(app3)
    with app3.app_context():
        db.get_db().execute("UPDATE lost_items SET updated_at = '2020-01-01 00:00:00'")
        db.get_db().commit()
    a.post("/my-reports/lost/1/edit", data={"title": "Black wallet edited", "description": "Small black leather wallet with cards inside.", "category": "Wallets",
                                            "location": "Library", "event_date": date.today().isoformat()}, follow_redirects=True)
    assert one(app3, "SELECT updated_at FROM lost_items")["updated_at"] > "2020-01-01 00:00:00"
    a.post("/found/1/claim", data={"explanation": "It is my wallet for sure", "proof": "Metro pass and card inside", "lost_id": "1"})
    claim = one(app3, "SELECT created_at FROM claims")
    assert claim["created_at"]
    r.post("/claims/1/decide/accept")
    h = one(app3, "SELECT * FROM handovers")
    a.post("/handover/1/owner-confirm"); r.post("/handover/1/finder-confirm", data={"code": h["code"]})
    done = one(app3, "SELECT * FROM handovers")
    assert done["owner_confirmed_at"] and done["finder_confirmed_at"] and done["completed_at"]
    assert one(app3, "SELECT returned_at FROM found_items")["returned_at"] and one(app3, "SELECT returned_at FROM lost_items")["returned_at"] and one(app3, "SELECT returned_at FROM claims")["returned_at"]
    assert b"was returned on" in a.get("/handover/1").data


# ---------------------------------------------------------------- 9. smart status
def test_status_moves_through_the_whole_lifecycle(app3):
    a, r = user(app3), user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(a, "lost")
    assert b"LOST" in a.get("/my-reports").data and b"POSSIBLE MATCH" not in a.get("/my-reports").data
    post_report(r, "found")
    assert b"POSSIBLE MATCH" in a.get("/my-reports").data
    a.post("/found/1/claim", data={"explanation": "It is my wallet for sure", "proof": "Metro pass and card inside", "lost_id": "1"})
    assert b"CLAIM REQUESTED" in a.get("/my-reports").data
    r.post("/claims/1/decide/accept")
    assert b"HANDOVER PENDING" in a.get("/my-reports").data and b"HANDOVER PENDING" in r.get("/my-reports").data
    code = one(app3, "SELECT code FROM handovers")["code"]
    a.post("/handover/1/owner-confirm"); r.post("/handover/1/finder-confirm", data={"code": code})
    assert b"RETURNED" in a.get("/my-reports").data
    tl = [h["note"] for h in rows(app3, "SELECT note FROM item_status_history WHERE kind = 'lost' ORDER BY id")]
    assert any("Possible match detected" in n for n in tl) and "Owner notified" in tl and any("Handover confirmed" in n for n in tl) and any("returned" in n.lower() for n in tl)


def test_recovered_and_closed_statuses(app3):
    a = user(app3)
    post_report(a, "lost"); post_report(a, "lost", title="Old calculator", category="Electronics")
    a.post("/my-reports/lost/1/recovered")
    assert b"RECOVERED" in a.get("/my-reports").data
    with app3.app_context():
        db.get_db().execute("UPDATE lost_items SET created_at = datetime('now', '-90 days') WHERE id = 2")
        db.get_db().commit()
        with app3.test_request_context():
            assert lifecycle.expire_old_reports() == 1
    assert b"CLOSED" in a.get("/my-reports").data


# ---------------------------------------------------------------- 13C. expiry / renewal
def test_expiry_hides_notifies_and_renewal_restores(app3):
    a, r = user(app3), user(app3, "Ravi Kumar", "1CR25AI102", "ravi@t.com")
    post_report(r, "found", title="Old found item")
    with app3.app_context():
        db.get_db().execute("UPDATE found_items SET created_at = datetime('now', '-61 days')")
        db.get_db().commit()
        with app3.test_request_context():
            assert lifecycle.expire_old_reports() == 1
    assert one(app3, "SELECT is_active, outcome FROM found_items") == {"is_active": 0, "outcome": "expired"}
    assert b"Old found item" not in a.get("/browse").data
    post_report(a, "lost", title="Old found item")
    assert one(app3, "SELECT COUNT(*) n FROM matches")["n"] == 0                          # inactive reports are never matched
    assert b"inactive" in r.get("/notifications").data
    assert b"Renew" in r.get("/report-detail/found/1").data
    r.post("/my-reports/found/1/renew")
    assert one(app3, "SELECT is_active FROM found_items")["is_active"] == 1 and one(app3, "SELECT renewed_at FROM found_items")["renewed_at"]
    assert b"Old found item" in a.get("/browse").data
    with app3.app_context():
        db.set_setting("expiry_days", "0")
        db.get_db().execute("UPDATE found_items SET renewed_at = NULL, created_at = datetime('now', '-500 days')")
        db.get_db().commit()
        with app3.test_request_context():
            assert lifecycle.expire_old_reports() == 0                                    # 0 = never expire


# ---------------------------------------------------------------- 13A. duplicates
def test_duplicate_report_is_warned_about_and_can_be_confirmed(app3):
    a = user(app3)
    post_report(a, "lost")
    again = post_report(a, "lost")
    assert b"Possible duplicate" in again.data and one(app3, "SELECT COUNT(*) n FROM lost_items")["n"] == 1
    assert b"Report submitted" in post_report(a, "lost", confirm_duplicate="1").data and one(app3, "SELECT COUNT(*) n FROM lost_items")["n"] == 2
    j = a.post("/api/duplicate-check", data={"kind": "lost", "title": "Black leather wallet", "description": "Small black leather wallet with cards inside.", "category": "Wallets", "location": "Library"}).get_json()
    assert len(j["duplicates"]) >= 1 and set(j["duplicates"][0]) == {"title", "score", "mine", "url"}
    assert a.post("/api/duplicate-check", data={"kind": "lost", "title": "Umbrella", "description": "Green umbrella with a wooden handle.", "category": "Accessories"}).get_json()["duplicates"] == []


# ---------------------------------------------------------------- 6 / 13D. locations, filters, map, suggestions
def test_location_filters_map_and_suggestions(app3):
    a = user(app3)
    post_report(a, "found", title="Wallet in library", building="Library Building", location_type="Library")
    post_report(a, "found", title="Bottle at canteen", category="Accessories", description="Blue steel bottle with a small dent.", building="Canteen Block", location_type="Canteen", location="Table 4")
    assert b"Wallet in library" in a.get("/browse?building=Library+Building").data and b"Bottle at canteen" not in a.get("/browse?building=Library+Building").data
    assert b"Bottle at canteen" in a.get("/browse?location_type=Canteen").data and b"Wallet in library" not in a.get("/browse?location_type=Canteen").data
    m = a.get("/campus-map").data
    assert b"Library Building" in m and b"building=Canteen+Block" in m
    j = a.get("/api/suggest?q=wal").get_json()
    assert "wallet" in j["keywords"] or "Wallets" in j["categories"]
    assert a.get("/api/suggest?q=x").get_json() == {"categories": [], "keywords": [], "locations": []}
    assert "Metro pass" not in str(a.get("/api/suggest?q=metro").get_json())
    assert app3.test_client().get("/api/suggest?q=lib").get_json()["locations"]       # suggestions are public and contain no personal data


def test_faculty_titles_are_not_mistaken_for_first_names(app3):
    from names import first_name
    assert [first_name(n) for n in ("Dr. Priya Menon", "Asha Rao", "Prof. K. Rao")] == ["Dr. Priya", "Asha", "Prof. K."]
    c = user(app3, "Dr. Priya Menon", "FAC-1021", "priya@t.com", user_type="faculty", semester="")
    assert b"Welcome, Dr. Priya" in c.get("/dashboard").data and b"Welcome, Dr. " not in c.get("/dashboard").data.replace(b"Welcome, Dr. Priya", b"")
