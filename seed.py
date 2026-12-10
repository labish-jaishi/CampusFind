"""Load clearly-labelled SAMPLE data for demos.  Run:  python seed.py
Demo accounts are listed in SETUP_AND_DEMO_ACCOUNTS.md. Delete instance/campusfind.db to re-seed.
Everything is created through the same functions the website uses (matching, notifications, claims, handover), so the demo shows real behaviour."""
import os

from PIL import Image, ImageDraw
from werkzeug.security import generate_password_hash

import claims_service as cs
import db
import items_service as its
import matching_service as ms
from app import create_app

app = create_app()
USERS = [  # name, usn/employee id, email, department, semester, password, role, type
    ("CampusFind Admin", "ADMIN001", "admin@campus.test", "Computer Science & Engineering", 0, "Admin@123", "admin", "staff"),
    ("Asha Rao", "1CR25AI101", "asha@campus.test", "Artificial Intelligence & Machine Learning", 3, "Student@123", "user", "student"),
    ("Ravi Kumar", "1CR25AI102", "ravi@campus.test", "Artificial Intelligence & Machine Learning", 3, "Student@123", "user", "student"),
    ("Meera Nair", "1CR25CS201", "meera@campus.test", "Computer Science & Engineering", 5, "Student@123", "user", "student"),
    ("Kiran Shetty", "1CR24EC301", "kiran@campus.test", "Electronics & Communication", 7, "Student@123", "user", "student"),
    ("Dr. Priya Menon", "FAC-1021", "priya@campus.test", "Information Science & Engineering", 0, "Faculty@123", "user", "faculty"),
    ("Suresh Gowda", "STF-2005", "suresh@campus.test", "Administrative Office", 0, "Staff@1234", "user", "staff"),
]
# key, kind, owner, title, category, description, location, type, building, floor, room, colour, brand, days_ago, time, private, shape, rgb, bg, offset, extra
ITEMS = [
    ("calc_l", "lost", 4, "Casio scientific calculator", "Electronics", "Casio fx-991 scientific calculator lost after the exam in block B.", "Exam hall", "Classroom", "Block B", "1", "B-104", "Black", "Casio", 25, "11:30", "Name scratched on the back", "calc", (40, 40, 45), (235, 238, 245), 0),
    ("calc_f", "found", 2, "Calculator found", "Electronics", "Found a Casio scientific calculator in a classroom of block B.", "Block B classroom", "Classroom", "Block B", "1", "B-104", "Black", "Casio", 24, "13:05", "Name scratched on the back", "calc", (35, 38, 42), (220, 226, 236), 12),
    ("id_l", "lost", 4, "Student ID card with blue lanyard", "ID Cards", "Student ID card on a blue lanyard lost near the main gate.", "Main gate", "Other", "Outdoors / Other", None, None, "Blue", None, 40, "08:40", "ID number ends with 301", "card", (40, 90, 200), (240, 240, 240), 0),
    ("id_f", "found", 1, "ID card on lanyard", "ID Cards", "Student ID card with a blue lanyard found at the main gate.", "Main gate", "Other", "Outdoors / Other", None, None, "Blue", None, 39, "09:15", "ID number ends with 301", "card", (45, 95, 195), (228, 232, 240), 10),
    ("wallet_l", "lost", 1, "Black leather wallet", "Wallets", "Small black leather wallet with a few cards and a metro pass.", "Canteen table", "Canteen", "Canteen Block", "Ground", None, "Black", None, 12, "13:20", "Contains a Canara Bank card and a metro pass", "wallet", (25, 25, 28), (238, 238, 238), 0),
    ("purse_f", "found", 3, "Brown leather purse", "Wallets", "Brown leather wallet found on a canteen table with a bus pass inside.", "Canteen table", "Canteen", "Canteen Block", "Ground", None, "Brown", None, 11, "14:00", "Bus pass in the name of A. Rao", "wallet", (120, 75, 35), (236, 234, 230), 8),
    ("watch_l", "lost", 1, "Black Casio digital wristwatch", "Watches", "Black Casio digital wristwatch with a resin strap, lost near the library.", "Library entrance", "Library", "Library Building", "Ground", None, "Black", "Casio", 6, "16:10", "Scratch on the glass at 4 o'clock; alarm set to 6:30", "watch", (20, 20, 22), (240, 240, 244), 0),
    ("watch_f", "found", 2, "Casio black digital watch", "Watches", "Casio digital watch, black, found on a bench outside the library.", "Bench outside the library", "Library", "Library Building", "Ground", None, "Black", "Casio", 5, "09:30", "Strap has a small cut near the buckle; alarm is set", "watch", (28, 28, 30), (222, 226, 222), 14),
    ("bag_l", "lost", 5, "Navy laptop bag", "Bags", "Navy blue laptop bag with a front zip pocket, left in the seminar room.", "Seminar room", "Auditorium", "Auditorium", "1", "S-2", "Blue", None, 4, "15:45", "Contains a grey charger and a red notebook", "bag", (25, 40, 95), (240, 240, 240), 0),
    ("bag_f", "found", 6, "Dark blue laptop bag", "Bags", "Dark blue laptop bag with a zip pocket found in the auditorium after an event.", "Auditorium seminar room", "Auditorium", "Auditorium", "1", "S-2", "Blue", None, 3, "10:20", "Grey charger and a notebook inside", "bag", (30, 45, 100), (225, 228, 238), 10),
    ("bottle_f", "found", 3, "Blue steel water bottle", "Accessories", "Blue steel bottle with a small dent found near the sports ground.", "Near the sports ground", "Playground", "Sports Ground", None, None, "Blue", None, 3, "17:30", "Sticker of a cricket team on the base", "bottle", (40, 100, 200), (236, 242, 236), 0),
    ("bottle_l", "lost", 2, "Blue steel water bottle", "Accessories", "Blue steel water bottle with a small dent, lost near the sports ground.", "Sports ground", "Playground", "Sports Ground", None, None, "Blue", None, 4, "17:00", "Cricket team sticker on the base", "bottle", (45, 95, 190), (245, 245, 245), 12),
    ("umb_f", "found", 4, "Black umbrella", "Accessories", "Black umbrella with a wooden handle found in the seminar hall.", "Seminar hall", "Auditorium", "Auditorium", "Ground", None, "Black", None, 2, "12:10", "Initials engraved on the handle", "umbrella", (22, 22, 25), (232, 236, 244), 0),
    ("hood_l", "lost", 3, "Grey college hoodie", "Clothing", "Grey college hoodie lost somewhere in the hostel common room.", "Hostel common room", "Hostel", "Hostel Block", "Ground", None, "Grey", None, 75, "20:00", "Name tag inside the hood", "jacket", (128, 130, 135), (240, 240, 240), 0),
]
SHAPES = {}


def photo(idx, shape, rgb, bg, off):
    """Simple illustrated sample photo (PNG, drawn with Pillow) so the demo can show real image comparison. Not real photographs."""
    im = Image.new("RGB", (400, 300), bg)
    d = ImageDraw.Draw(im)
    x = off
    if shape == "wallet":
        d.rounded_rectangle((70 + x, 100, 330 + x, 220), 18, fill=rgb); d.rounded_rectangle((70 + x, 100, 330 + x, 135), 14, fill=tuple(min(255, c + 25) for c in rgb)); d.ellipse((290 + x, 150, 312 + x, 172), fill=(220, 190, 120))
    elif shape == "watch":
        d.rounded_rectangle((180 + x, 20, 220 + x, 280), 12, fill=rgb); d.ellipse((120 + x, 80, 280 + x, 220), fill=(15, 15, 18), outline=(150, 150, 155), width=6); d.rectangle((150 + x, 135, 250 + x, 165), fill=(170, 230, 190))
    elif shape == "calc":
        d.rounded_rectangle((120 + x, 30, 280 + x, 270), 16, fill=rgb); d.rectangle((136 + x, 48, 264 + x, 90), fill=(185, 235, 200))
        for r in range(4):
            for c in range(4):
                d.rectangle((136 + x + c * 32, 108 + r * 36, 158 + x + c * 32, 128 + r * 36), fill=(170, 175, 180))
    elif shape == "card":
        d.rectangle((190 + x, 10, 210 + x, 90), fill=rgb); d.rounded_rectangle((100 + x, 90, 300 + x, 240), 14, fill=(250, 250, 250), outline=(180, 185, 195)); d.ellipse((120 + x, 115, 170 + x, 165), fill=rgb); d.rectangle((185 + x, 125, 285 + x, 135), fill=(110, 120, 140)); d.rectangle((185 + x, 150, 250 + x, 160), fill=(110, 120, 140))
    elif shape == "bag":
        d.rounded_rectangle((100 + x, 90, 300 + x, 255), 22, fill=rgb); d.arc((150 + x, 30, 250 + x, 130), 180, 360, fill=rgb, width=10); d.rounded_rectangle((130 + x, 170, 270 + x, 220), 8, fill=tuple(min(255, c + 20) for c in rgb))
    elif shape == "bottle":
        d.rounded_rectangle((165 + x, 20, 235 + x, 55), 8, fill=(30, 40, 70)); d.rounded_rectangle((140 + x, 55, 260 + x, 280), 20, fill=rgb); d.rectangle((140 + x, 140, 260 + x, 165), fill=tuple(min(255, c + 60) for c in rgb))
    elif shape == "umbrella":
        d.pieslice((60 + x, 40, 340 + x, 250), 180, 360, fill=rgb); d.rectangle((196 + x, 145, 204 + x, 270), fill=(120, 80, 40)); d.arc((196 + x, 250, 226 + x, 285), 0, 180, fill=(120, 80, 40), width=7)
    else:
        d.rounded_rectangle((90 + x, 70, 310 + x, 240), 30, fill=rgb)
    name = f"sample_{idx}.png"
    im.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
    return name


with app.app_context():
    conn = db.get_db()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        raise SystemExit("Database already has data; delete instance/campusfind.db to re-seed.")
    uids = [conn.execute("INSERT INTO users (name, usn, email, department, semester, password_hash, role, user_type) VALUES (?,?,?,?,?,?,?,?)",
                         (n, u, e, d, s, generate_password_hash(p), r, t)).lastrowid for n, u, e, d, s, p, r, t in USERS]
    ids = {}
    with app.test_request_context():
        for n, (key, kind, o, title, cat, desc, loc, ltype, bld, flr, room, colour, brand, ago, tm, priv, shape, rgb, bg, off) in enumerate(ITEMS):
            clean = {"title": title, "category": cat, "description": desc, "event_date": None, "event_time": tm, "location": loc, "location_type": ltype, "building": bld, "floor": flr,
                     "room": room, "color": colour, "brand": brand, "is_valuable": 0, "private_details": priv}
            clean["event_date"] = conn.execute("SELECT date('now', ?)", (f"-{ago} days",)).fetchone()[0]
            iid = its.create_item(kind, uids[o], clean, "verified")
            its.attach_images(kind, iid, [photo(n, shape, rgb, bg, off)])
            conn.execute(f"UPDATE {db.TABLE[kind]} SET created_at = datetime('now', ?, ?), updated_at = datetime('now', ?, ?) WHERE id = ?", (f"-{ago} days", "-3 hours", f"-{ago} days", "-3 hours", iid))
            db.log_status(kind, iid, f"Sample {kind} report submitted by {USERS[o][0]} (seed data)")
            ids[key] = iid
            ms.refresh_matches(kind, iid)
        # the old hoodie report expired automatically (CLOSED)
        conn.execute("UPDATE lost_items SET is_active = 0, outcome = 'expired', closed_at = datetime('now', '-15 days') WHERE id = ?", (ids["hood_l"],))
        db.log_status("lost", ids["hood_l"], "Report became inactive after 60 days (CLOSED). The owner can renew it.")

        def claim(found_key, lost_key, user, explanation, proof, status="pending", decided_by=None):
            f = conn.execute("SELECT * FROM found_items WHERE id = ?", (ids[found_key],)).fetchone()
            cid = conn.execute("INSERT INTO claims (found_id, lost_id, user_id, explanation, proof, proof_similarity) VALUES (?,?,?,?,?,0.5)",
                               (f["id"], ids[lost_key] if lost_key else None, uids[user], explanation, proof)).lastrowid
            db.log_status("found", f["id"], f"Claim submitted by {USERS[user][0]}")
            if status == "pending":
                db.notify(f["user_id"], f"Someone submitted a claim for the found item '{f['title']}'. Review it securely in CampusFind.", f"/claims/{cid}", "claim")
            return cid, f

        # 1) completed handover: calculator (Kiran's claim, Ravi accepted, both confirmed)
        cid, f = claim("calc_f", "calc_l", 4, "It is my calculator from the exam.", "Name scratched on the back of the calculator")
        cs.approve(conn, cid, f["id"], ids["calc_l"], uids[4], f["user_id"], f["title"], None, "finder")
        hid = conn.execute("SELECT id FROM handovers WHERE claim_id = ?", (cid,)).fetchone()["id"]
        conn.execute("UPDATE handovers SET finder_confirmed_at = datetime('now', '-20 days'), finder_method = 'code', owner_confirmed_at = datetime('now', '-20 days', '+2 minutes') WHERE id = ?", (hid,))
        cs.handover_event(conn, hid, uids[2], "finder_confirmed_code"); cs.handover_event(conn, hid, uids[4], "owner_confirmed")
        cs.complete(conn, cid, "both")
        # 2) handover pending: ID card (Kiran's claim accepted by Asha, waiting for the meeting)
        cid, f = claim("id_f", "id_l", 4, "This is my ID card.", "My ID number ends with 301")
        cs.approve(conn, cid, f["id"], ids["id_l"], uids[4], f["user_id"], f["title"], None, "finder")
        # 3) claim waiting for the finder: Asha claims Ravi's found watch
        claim("watch_f", "watch_l", 1, "This is my watch, I lost it near the library.", "Scratch on the glass and alarm set to 6:30")
        # 4) disputed decision for the administrator: Meera claims Kiran's umbrella, Kiran declines, Meera disputes
        cid, f = claim("umb_f", None, 3, "I think this is my umbrella.", "It is black")
        conn.execute("UPDATE claims SET status = 'rejected', decided_by = 'finder', finder_note = 'The proof does not match the handle engraving.', finder_decision_at = datetime('now', '-1 day'), reviewed_at = datetime('now', '-1 day'), "
                     "disputed = 1, dispute_reason = 'I am sure it is mine; the engraving is my brother''s initials.' WHERE id = ?", (cid,))
        db.log_status("found", f["id"], "Claim not accepted by the finder")
        db.notify_admins("Meera Nair disputed a rejected claim for 'Black umbrella'.", f"/admin/claims/{cid}", "claim")
        # messages: an accepted conversation about the watch and a pending request about the bag
        cv = conn.execute("INSERT INTO conversations (owner_id, finder_id, lost_id, found_id, initiated_by, status, responded_at) VALUES (?,?,?,?,?, 'accepted', datetime('now', '-4 days'))",
                          (uids[1], uids[2], ids["watch_l"], ids["watch_f"], uids[1])).lastrowid
        for who, text, ago in ((1, "Hi Ravi, I think the watch you found is mine. Can we meet at the library?", "-5 days"), (2, "Sure! I am free after the 4 pm class. Can you describe it?", "-4 days"), (1, "Black Casio with a scratch on the glass. See you at 4:15.", "-1 days")):
            conn.execute("INSERT INTO messages (conversation_id, sender_id, body, created_at, read_at) VALUES (?,?,?, datetime('now', ?), CASE WHEN ? = 2 THEN datetime('now', ?) ELSE NULL END)", (cv, uids[who], text, ago, who, ago))
        conn.execute("UPDATE conversations SET last_message_at = datetime('now', '-1 days') WHERE id = ?", (cv,))
        cv2 = conn.execute("INSERT INTO conversations (owner_id, finder_id, lost_id, found_id, initiated_by, status) VALUES (?,?,?,?,?, 'pending')", (uids[5], uids[6], ids["bag_l"], ids["bag_f"], uids[5])).lastrowid
        conn.execute("INSERT INTO messages (conversation_id, sender_id, body) VALUES (?,?,?)", (cv2, uids[5], "Hello, that dark blue bag may be mine. Could I collect it today?"))
        db.notify(uids[2], "New message from Asha about 'Casio black digital watch'.", f"/messages/{cv}", "message")
        db.notify(uids[6], "Priya sent you a contact request about 'Dark blue laptop bag'.", f"/messages/{cv2}", "message")
        # make history timestamps follow each report's own date so the timeline looks natural
        for kind, tbl in db.TABLE.items():
            for r in conn.execute(f"SELECT id, created_at FROM {tbl}").fetchall():
                for k, h in enumerate(conn.execute("SELECT id FROM item_status_history WHERE kind = ? AND item_id = ? ORDER BY id", (kind, r["id"])).fetchall()):
                    conn.execute("UPDATE item_status_history SET created_at = datetime(?, ?) WHERE id = ?", (r["created_at"], f"+{k * 7} minutes", h["id"]))
        # align claim / handover / return / update times with each report's own timeline (so the demo reads like a real history)
        def at(kind, col, like):
            return f"(SELECT created_at FROM item_status_history h WHERE h.kind = '{kind}' AND h.item_id = {col} AND h.note LIKE '{like}' ORDER BY h.id LIMIT 1)"
        conn.execute(f"UPDATE claims SET created_at = COALESCE({at('found', 'claims.found_id', 'Claim submitted%')}, created_at)")
        conn.execute(f"UPDATE claims SET approved_at = {at('found', 'claims.found_id', 'Claim approved%')}, reviewed_at = {at('found', 'claims.found_id', 'Claim approved%')} WHERE approved_at IS NOT NULL")
        conn.execute(f"UPDATE claims SET returned_at = {at('found', 'claims.found_id', 'Item returned to owner')}, reviewed_at = {at('found', 'claims.found_id', 'Item returned to owner')} WHERE status = 'returned'")
        conn.execute(f"UPDATE found_items SET returned_at = {at('found', 'found_items.id', 'Item returned to owner')} WHERE status = 'returned'")
        conn.execute(f"UPDATE lost_items SET returned_at = {at('lost', 'lost_items.id', 'Item returned to owner')} WHERE status = 'returned'")
        conn.execute("UPDATE handovers SET created_at = (SELECT approved_at FROM claims c WHERE c.id = handovers.claim_id)")
        conn.execute("UPDATE handovers SET finder_confirmed_at = (SELECT datetime(returned_at, '-4 minutes') FROM claims c WHERE c.id = handovers.claim_id), owner_confirmed_at = (SELECT datetime(returned_at, '-1 minutes') FROM claims c WHERE c.id = handovers.claim_id), completed_at = (SELECT returned_at FROM claims c WHERE c.id = handovers.claim_id) WHERE status = 'completed'")
        conn.execute("UPDATE handover_events SET created_at = (SELECT h.created_at FROM handovers h WHERE h.id = handover_events.handover_id) WHERE event = 'created'")
        conn.execute("UPDATE handover_events SET created_at = (SELECT h.completed_at FROM handovers h WHERE h.id = handover_events.handover_id) WHERE event != 'created'")
        for kind, tbl in db.TABLE.items():
            conn.execute(f"UPDATE {tbl} SET updated_at = COALESCE((SELECT MAX(created_at) FROM item_status_history h WHERE h.kind = '{kind}' AND h.item_id = {tbl}.id), created_at)")
        db.admin_log(uids[0], "seed", "sample data loaded")
    conn.commit()
print("Seeded sample data. Run: flask --app app run --debug")
