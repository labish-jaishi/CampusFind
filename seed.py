"""Load clearly-labeled SAMPLE data for demos.  Run:  python seed.py
Demo accounts are listed in SETUP_AND_DEMO_ACCOUNTS.md. Delete instance/campusfind.db to re-seed."""
from werkzeug.security import generate_password_hash

import db
import matching_service as ms
from app import create_app

app = create_app()
USERS = [  # name, usn, email, dept, sem, password, role
    ("CampusFind Admin", "ADMIN001", "admin@campus.test", "Computer Science & Engineering", 1, "Admin@123", "admin"),
    ("Asha Rao", "1CR25AI101", "asha@campus.test", "Artificial Intelligence & Machine Learning", 3, "Student@123", "user"),
    ("Ravi Kumar", "1CR25AI102", "ravi@campus.test", "Artificial Intelligence & Machine Learning", 3, "Student@123", "user"),
    ("Meera Nair", "1CR25CS201", "meera@campus.test", "Computer Science & Engineering", 5, "Student@123", "user"),
    ("Kiran Shetty", "1CR24EC301", "kiran@campus.test", "Electronics & Communication", 7, "Student@123", "user"),
]
# kind, owner index, title, category, description, location, days_ago, private, status
ITEMS = [
    ("lost", 1, "Black Casio digital wristwatch", "Watches", "Black Casio digital wristwatch with a resin strap, lost near the library.", "Library", 6, "Scratch on the glass at 4 o'clock; alarm set to 6:30", "open"),
    ("found", 2, "Casio black digital watch", "Watches", "Casio digital watch, black, found on a bench outside the library.", "Library entrance", 5, "Strap has a small cut near the buckle; alarm is set", "open"),
    ("lost", 1, "Black leather wallet", "Wallets", "Small black leather wallet with a few cards and a metro pass.", "Canteen", 12, "Contains a Canara Bank card and a metro pass", "open"),
    ("found", 3, "Brown leather purse", "Wallets", "Brown leather wallet found on a canteen table with a bus pass inside.", "Canteen", 11, "Bus pass in the name of A. Rao", "open"),
    ("lost", 4, "Casio scientific calculator", "Electronics", "Casio fx-991 scientific calculator lost after the exam in block B.", "Block B", 25, "Name scratched on the back", "returned"),
    ("found", 2, "Calculator found", "Electronics", "Found a Casio scientific calculator in a classroom of block B.", "Block B", 24, "Name scratched on the back", "returned"),
    ("found", 3, "Blue steel water bottle", "Accessories", "Blue steel bottle with a small dent found near the sports ground.", "Sports ground", 3, "Sticker of a cricket team on the base", "open"),
    ("lost", 4, "Student ID card with blue lanyard", "ID Cards", "Student ID card on a blue lanyard lost near the main gate.", "Main gate", 40, "ID number ends with 301", "open"),
    ("found", 1, "ID card on lanyard", "ID Cards", "Student ID card with a blue lanyard found at the main gate.", "Main gate", 39, "ID number ends with 301", "claimed"),
    ("found", 4, "Black umbrella", "Accessories", "Black umbrella with a wooden handle found in the seminar hall.", "Seminar hall", 2, "Initials engraved on the handle", "open"),
]
with app.app_context():
    conn = db.get_db()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        raise SystemExit("Database already has data; delete instance/campusfind.db to re-seed.")
    uids = [conn.execute("INSERT INTO users (name, usn, email, department, semester, password_hash, role) VALUES (?,?,?,?,?,?,?)",
                         (n, u, e, d, s, generate_password_hash(p), r)).lastrowid for n, u, e, d, s, p, r in USERS]
    with app.test_request_context():
        ids = []
        for kind, o, title, cat, desc, loc, ago, priv, status in ITEMS:
            cur = conn.execute(f"INSERT INTO {db.TABLE[kind]} (user_id, title, category, description, event_date, location, private_details, status, created_at) "
                               "VALUES (?,?,?,?, date('now', ?), ?, ?, ?, datetime('now', ?))",
                               (uids[o], title, cat, desc, f"-{ago} days", loc, priv, status, f"-{ago} days"))
            ids.append((kind, cur.lastrowid))
            db.log_status(kind, cur.lastrowid, f"Sample report by {USERS[o][0]} (seed data)")
            ms.refresh_matches(kind, cur.lastrowid)
        # sample claims: one returned (calculator), one approved (ID card), one pending (watch)
        def claim(found_idx, lost_idx, user, status, proof):
            f, l = ids[found_idx][1], ids[lost_idx][1] if lost_idx is not None else None
            conn.execute("INSERT INTO claims (found_id, lost_id, user_id, explanation, proof, proof_similarity, status, reviewed_at) VALUES (?,?,?,?,?,?,?,?)",
                         (f, l, uids[user], "This item belongs to me.", proof, 0.5, status, None if status == "pending" else "2000-01-01"))
        claim(5, 4, 4, "returned", "Name scratched on the back of the calculator")
        claim(8, 7, 4, "approved", "My ID number ends with 301")
        claim(1, 0, 1, "pending", "Scratch on the glass and alarm set to 6:30")
        db.admin_log(uids[0], "seed", "sample data loaded")
    conn.commit()
print("Seeded sample data. Run: flask --app app run --debug")
