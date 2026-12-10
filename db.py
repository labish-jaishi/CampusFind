from names import first_name
"""SQLite data layer. One connection per request; schema is created on start-up."""
import sqlite3
from flask import current_app, g

TABLE = {"lost": "lost_items", "found": "found_items"}   # whitelist: never build table names from user input

# Columns added in CampusFind 3.0. New databases get them in CREATE TABLE; older databases get them from _migrate().
ITEM_EXTRA = {
    "location_type": "TEXT", "building": "TEXT", "floor": "TEXT", "room": "TEXT", "event_time": "TEXT",
    "color": "TEXT", "brand": "TEXT", "updated_at": "TEXT", "renewed_at": "TEXT",
    "is_active": "INTEGER NOT NULL DEFAULT 1",     # 0 = expired / closed (hidden from matching and browsing; owner can renew)
    "outcome": "TEXT",                              # recovered | expired | closed
    "closed_at": "TEXT", "returned_at": "TEXT",
    "is_valuable": "INTEGER NOT NULL DEFAULT 0",    # finder marked it valuable / sensitive: claims then need an administrator
    "hidden": "INTEGER NOT NULL DEFAULT 0",         # moderation: hidden by an administrator
}
EXTRA = {
    "users": {"user_type": "TEXT NOT NULL DEFAULT 'student'", "avatar": "TEXT"},
    "notifications": {"kind": "TEXT NOT NULL DEFAULT 'general'"},
    "matches": {"text_score": "REAL", "image_score": "REAL", "image_method": "TEXT", "category_match": "INTEGER", "location_match": "INTEGER",
                "color_match": "INTEGER", "brand_match": "INTEGER", "date_score": "REAL", "updated_at": "TEXT"},
    "claims": {"needs_admin": "INTEGER NOT NULL DEFAULT 0", "flag_reason": "TEXT", "finder_note": "TEXT", "finder_decision_at": "TEXT",
               "decided_by": "TEXT", "approved_at": "TEXT", "returned_at": "TEXT", "disputed": "INTEGER NOT NULL DEFAULT 0",
               "dispute_reason": "TEXT", "resolution_note": "TEXT"},
}
_ITEM_COLS = """
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    image TEXT,
    event_date TEXT NOT NULL,
    location TEXT NOT NULL,
    private_details TEXT,                 -- never shown publicly; used only for ownership verification
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'claimed', 'returned')),
    verification TEXT NOT NULL DEFAULT 'pending' CHECK (verification IN ('pending', 'verified', 'rejected')),  -- admin approval of the report
    admin_note TEXT,                      -- reason shown to the reporter when a report is rejected
    reviewed_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP""" + "".join(f",\n    {c} {d}" for c, d in ITEM_EXTRA.items())

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    usn TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    semester INTEGER NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),   -- permission level
    user_type TEXT NOT NULL DEFAULT 'student',                           -- student | faculty | staff
    avatar TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS lost_items ({_ITEM_COLS});
CREATE TABLE IF NOT EXISTS found_items ({_ITEM_COLS});
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lost_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE CASCADE,
    found_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
    score REAL NOT NULL,
    review TEXT NOT NULL DEFAULT 'new' CHECK (review IN ('new', 'confirmed', 'dismissed')),   -- admin decision on the pair
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (lost_id, found_id)
);
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    found_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
    lost_id INTEGER REFERENCES lost_items(id) ON DELETE SET NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    explanation TEXT NOT NULL,
    proof TEXT NOT NULL,                  -- private proof: visible to administrators only
    proof_similarity REAL,                -- advisory text similarity vs the finder's private details (admin only)
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'returned')),
    admin_note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message TEXT NOT NULL,
    link TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS admin_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS item_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('lost', 'found')),
    item_id INTEGER NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS password_resets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS item_images (                 -- every photo of a report (items.image keeps the first one for old code)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('lost', 'found')),
    item_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    embedding BLOB,                                       -- float32 image embedding used for visual matching
    embed_model TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS conversations (                -- a contact request and, once accepted, the message thread
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,    -- the person who lost the item
    finder_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- the person who found it
    lost_id INTEGER REFERENCES lost_items(id) ON DELETE SET NULL,
    found_id INTEGER REFERENCES found_items(id) ON DELETE SET NULL,
    initiated_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    responded_at TEXT,
    last_message_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'contact', 'system')),   -- 'contact' = details the sender chose to share
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at TEXT
);
CREATE TABLE IF NOT EXISTS handovers (                    -- one per approved claim
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id INTEGER NOT NULL UNIQUE REFERENCES claims(id) ON DELETE CASCADE,
    code TEXT NOT NULL,                                   -- short code shown to the owner, typed by the finder
    token TEXT NOT NULL UNIQUE,                           -- secret inside the QR code
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finder_confirmed_at TEXT, finder_method TEXT,         -- 'code' | 'qr' | 'admin'
    owner_confirmed_at TEXT, completed_at TEXT
);
CREATE TABLE IF NOT EXISTS handover_events (              -- QR / code confirmation records and the handover audit trail
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handover_id INTEGER NOT NULL REFERENCES handovers(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    event TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS item_flags (                   -- "report this item as inappropriate"
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('lost', 'found')),
    item_id INTEGER NOT NULL,
    reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'dismissed', 'actioned')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at TEXT
);
"""
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_images_item ON item_images (kind, item_id);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages (conversation_id);
CREATE INDEX IF NOT EXISTS idx_conv_owner ON conversations (owner_id);
CREATE INDEX IF NOT EXISTS idx_conv_finder ON conversations (finder_id);
CREATE INDEX IF NOT EXISTS idx_notes_user ON notifications (user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_history_item ON item_status_history (kind, item_id);
"""
DEFAULT_SETTINGS = {
    "alert_threshold": "0.30", "registration_open": "1", "admin_contact": "",
    "require_report_verification": "0",   # 1 = every new report waits for an administrator (the CampusFind 2.0 behaviour)
    "claim_mode": "peer",                 # peer = the finder reviews claims, admins only handle flagged ones; admin = every claim goes to an administrator
    "expiry_days": "60",                  # reports older than this become inactive (0 = never); the owner can renew
    "timezone": "Asia/Kolkata", "review_categories": "ID Cards,Electronics", "email_domain": "",
}


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _migrate(conn):
    """Upgrade a database created by an older version without losing any rows. Safe to run on every start."""
    for tbl in TABLE.values():
        cols = _columns(conn, tbl)
        if "verification" not in cols:
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN verification TEXT NOT NULL DEFAULT 'pending'")
            conn.execute(f"UPDATE {tbl} SET verification = 'verified'")      # old reports were already live
        for col in ("admin_note", "reviewed_at"):
            if col not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} TEXT")
        for col, ddl in ITEM_EXTRA.items():
            if col not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}")
        conn.execute(f"UPDATE {tbl} SET updated_at = created_at WHERE updated_at IS NULL")
        kind = "lost" if tbl == "lost_items" else "found"
        conn.execute(f"INSERT INTO item_images (kind, item_id, filename, position) SELECT '{kind}', id, image, 0 FROM {tbl} "
                     f"WHERE image IS NOT NULL AND image != '' AND NOT EXISTS (SELECT 1 FROM item_images x WHERE x.kind = '{kind}' AND x.item_id = {tbl}.id)")
    if "review" not in _columns(conn, "matches"):
        conn.execute("ALTER TABLE matches ADD COLUMN review TEXT NOT NULL DEFAULT 'new'")
    for tbl, extra in EXTRA.items():
        cols = _columns(conn, tbl)
        for col, ddl in extra.items():
            if col not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}")
    conn.executescript(INDEXES)


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        conn = get_db()
        conn.executescript(SCHEMA)
        _migrate(conn)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
        conn.commit()


# ---- small helpers used across modules ----
def get_setting(key, default=""):
    row = get_db().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    get_db().execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (key, str(value)))


def log_status(kind, item_id, note):
    get_db().execute("INSERT INTO item_status_history (kind, item_id, note) VALUES (?, ?, ?)", (kind, item_id, note))


def notify(user_id, message, link=None, kind="general"):
    get_db().execute("INSERT INTO notifications (user_id, message, link, kind) VALUES (?, ?, ?, ?)", (user_id, message, link, kind))


def notify_admins(message, link=None, kind="admin"):
    for r in get_db().execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1").fetchall():
        notify(r["id"], message, link, kind)


def touch(kind, item_id):
    """Record 'last updated' for a report (server clock)."""
    get_db().execute(f"UPDATE {TABLE[kind]} SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (item_id,))


def images_of(kind, item_id):
    return get_db().execute("SELECT * FROM item_images WHERE kind = ? AND item_id = ? ORDER BY position, id", (kind, item_id)).fetchall()


def history_of(kind, item_id):
    """The item's timeline. Notes keep full names for the audit trail, but everybody except an administrator sees first names only,
    so a public page never reveals who a finder or claimant is beyond a first name (this also covers history written by older versions)."""
    rows = [dict(r) for r in get_db().execute("SELECT * FROM item_status_history WHERE kind = ? AND item_id = ? ORDER BY id", (kind, item_id)).fetchall()]
    if g.get("user") is not None and g.user["role"] == "admin":
        return rows
    me = g.user["name"] if g.get("user") is not None else None
    names = sorted({r["name"] for r in get_db().execute("SELECT name FROM users") if " " in r["name"].strip() and r["name"] != me}, key=len, reverse=True)
    for r in rows:
        for full in names:
            if full in r["note"]:
                r["note"] = r["note"].replace(full, first_name(full))
    return rows


def admin_log(admin_id, action, detail=""):
    get_db().execute("INSERT INTO admin_activity (admin_id, action, detail) VALUES (?, ?, ?)", (admin_id, action, detail))


def recent_items(kind, limit=12, statuses=("open", "claimed", "returned")):
    """Public-safe item cards for dashboards: private_details is deliberately never selected."""
    import status as st
    marks = ",".join("?" * len(statuses))
    thr = get_setting("alert_threshold", "0.30")
    rows = get_db().execute(
        f"SELECT i.id, i.title, i.category, i.description, i.image, i.event_date, i.event_time, i.location, i.location_type, i.building, i.floor, i.room, i.color, i.brand, "
        f"i.status, i.outcome, i.is_active, i.hidden, i.created_at, i.user_id, u.name AS reporter, '{kind}' AS kind, "
        f"(i.created_at >= datetime('now', '-1 day')) AS is_new, {st.state_cols(kind, 'i', thr)} "
        f"FROM {TABLE[kind]} i JOIN users u ON u.id = i.user_id WHERE i.verification = 'verified' AND i.hidden = 0 AND i.is_active = 1 AND i.status IN ({marks}) "
        f"ORDER BY i.id DESC LIMIT ?", (*statuses, limit)).fetchall()
    return st.annotate(kind, rows)


def pending_report_count():
    c = get_db()
    return sum(c.execute(f"SELECT COUNT(*) FROM {t} WHERE verification = 'pending'").fetchone()[0] for t in TABLE.values())


def community_feed(limit=12):
    """Latest lost and found reports together, newest first."""
    rows = list(recent_items("lost", limit)) + list(recent_items("found", limit))
    return sorted(rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)
