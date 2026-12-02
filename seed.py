"""Load clearly-labeled SAMPLE data for demos.  Run:  python seed.py
Creates: admin@campus.test / admin123, asha@campus.test / student123, ravi@campus.test / student123
(Change/remove these before any real deployment.)"""
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import db
from app import create_app
from matching_service import notify_matches

app = create_app()
today = date.today()
d = lambda n: (today - timedelta(days=n)).isoformat()

with app.app_context():
    conn = db.get_db()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        raise SystemExit("Database already has data; delete instance/campusfind.db to re-seed.")
    users = [("Admin", "admin@campus.test", "admin123", "admin"),
             ("Asha Rao", "asha@campus.test", "student123", "user"),
             ("Ravi Kumar", "ravi@campus.test", "student123", "user")]
    ids = {}
    for name, email, pw, role in users:
        cur = conn.execute("INSERT INTO users (name,email,password_hash,role) VALUES (?,?,?,?)",
                           (name, email, generate_password_hash(pw), role))
        ids[email] = cur.lastrowid
    asha, ravi = ids["asha@campus.test"], ids["ravi@campus.test"]
    rows = [  # kind, title, description, category, location, date, private, user
        ("lost", "Black leather wallet", "Small black leather wallet lost near the library, has some cards inside.",
         "Wallet / Cards", "Library", d(3), "Contains a Canara Bank card and a metro pass", asha),
        ("found", "Black wallet", "Black leather wallet found by the library entrance.",
         "Wallet / Cards", "Library entrance", d(2), "Has a metro pass and a Canara Bank card inside", ravi),
        ("found", "Blue water bottle", "Blue steel bottle with a small dent found on a canteen table.",
         "Bottle / Lunchbox", "Canteen", d(1), "Sticker of a cricket team on the base", ravi),
        ("lost", "Casio calculator", "Casio fx-991 scientific calculator lost after exam in block B.",
         "Electronics", "Block B", d(4), "Name written inside the cover", asha),
        ("found", "ID card with lanyard", "Student ID card on a blue lanyard found at the main gate.",
         "ID card", "Main gate", d(1), None, ravi),
    ]
    for kind, title, desc, cat, loc, dt, priv, uid in rows:
        cur = conn.execute("INSERT INTO items (kind,title,description,category,location,event_date,private_details,user_id) "
                           "VALUES (?,?,?,?,?,?,?,?)", (kind, title, desc, cat, loc, dt, priv, uid))
        db.log_status(cur.lastrowid, "Sample record (seed data)")
    for (item_id,) in conn.execute("SELECT id FROM items WHERE kind = 'lost'").fetchall():
        notify_matches(conn, item_id)
    conn.commit()
print("Seeded sample data. Run: flask --app app run --debug")
