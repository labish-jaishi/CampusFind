BEGIN TRANSACTION;
CREATE TABLE admin_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO "admin_activity" VALUES(1,1,'seed','sample data loaded','2026-12-09 07:34:53');
CREATE TABLE chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE claims (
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
INSERT INTO "claims" VALUES(1,3,3,5,'This item belongs to me.','Name scratched on the back of the calculator',0.5,'returned',NULL,'2026-12-09 07:34:53','2000-01-01');
INSERT INTO "claims" VALUES(2,5,4,5,'This item belongs to me.','My ID number ends with 301',0.5,'approved',NULL,'2026-12-09 07:34:53','2000-01-01');
INSERT INTO "claims" VALUES(3,1,1,2,'This item belongs to me.','Scratch on the glass and alarm set to 6:30',0.5,'pending',NULL,'2026-12-09 07:34:53',NULL);
CREATE TABLE found_items (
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
INSERT INTO "found_items" VALUES(1,3,'Casio black digital watch','Watches','Casio digital watch, black, found on a bench outside the library.','sample_1.svg','2026-12-04','Library entrance','Strap has a small cut near the buckle; alarm is set','open','verified',NULL,NULL,'2026-12-04 07:34:53');
INSERT INTO "found_items" VALUES(2,4,'Brown leather purse','Wallets','Brown leather wallet found on a canteen table with a bus pass inside.','sample_3.svg','2026-11-28','Canteen','Bus pass in the name of A. Rao','open','verified',NULL,NULL,'2026-11-28 07:34:53');
INSERT INTO "found_items" VALUES(3,3,'Calculator found','Electronics','Found a Casio scientific calculator in a classroom of block B.','sample_5.svg','2026-11-15','Block B','Name scratched on the back','returned','verified',NULL,NULL,'2026-11-15 07:34:53');
INSERT INTO "found_items" VALUES(4,4,'Blue steel water bottle','Accessories','Blue steel bottle with a small dent found near the sports ground.','sample_6.svg','2026-12-06','Sports ground','Sticker of a cricket team on the base','open','verified',NULL,NULL,'2026-12-06 07:34:53');
INSERT INTO "found_items" VALUES(5,2,'ID card on lanyard','ID Cards','Student ID card with a blue lanyard found at the main gate.','sample_8.svg','2026-10-31','Main gate','ID number ends with 301','claimed','verified',NULL,NULL,'2026-10-31 07:34:53');
INSERT INTO "found_items" VALUES(6,5,'Black umbrella','Accessories','Black umbrella with a wooden handle found in the seminar hall.','sample_9.svg','2026-12-07','Seminar hall','Initials engraved on the handle','open','verified',NULL,NULL,'2026-12-07 07:34:53');
INSERT INTO "found_items" VALUES(7,5,'Black umbrella with wooden handle','Accessories','Black umbrella, wooden handle, left in the seminar hall.','sample_11.svg','2026-12-09','Seminar hall','Initials engraved on the handle','open','pending',NULL,NULL,'2026-12-09 07:34:53');
CREATE TABLE item_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('lost', 'found')),
    item_id INTEGER NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO "item_status_history" VALUES(1,'lost',1,'Sample report by Asha Rao (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(2,'found',1,'Sample report by Ravi Kumar (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(3,'lost',2,'Sample report by Asha Rao (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(4,'found',2,'Sample report by Meera Nair (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(5,'lost',3,'Sample report by Kiran Shetty (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(6,'found',3,'Sample report by Ravi Kumar (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(7,'found',4,'Sample report by Meera Nair (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(8,'lost',4,'Sample report by Kiran Shetty (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(9,'found',5,'Sample report by Asha Rao (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(10,'found',6,'Sample report by Kiran Shetty (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(11,'lost',5,'Sample report by Ravi Kumar (seed data)','2026-12-09 07:34:53');
INSERT INTO "item_status_history" VALUES(12,'found',7,'Sample report by Kiran Shetty (seed data)','2026-12-09 07:34:53');
CREATE TABLE lost_items (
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
INSERT INTO "lost_items" VALUES(1,2,'Black Casio digital wristwatch','Watches','Black Casio digital wristwatch with a resin strap, lost near the library.','sample_0.svg','2026-12-03','Library','Scratch on the glass at 4 o''clock; alarm set to 6:30','open','verified',NULL,NULL,'2026-12-03 07:34:53');
INSERT INTO "lost_items" VALUES(2,2,'Black leather wallet','Wallets','Small black leather wallet with a few cards and a metro pass.','sample_2.svg','2026-11-27','Canteen','Contains a Canara Bank card and a metro pass','open','verified',NULL,NULL,'2026-11-27 07:34:53');
INSERT INTO "lost_items" VALUES(3,5,'Casio scientific calculator','Electronics','Casio fx-991 scientific calculator lost after the exam in block B.','sample_4.svg','2026-11-14','Block B','Name scratched on the back','returned','verified',NULL,NULL,'2026-11-14 07:34:53');
INSERT INTO "lost_items" VALUES(4,5,'Student ID card with blue lanyard','ID Cards','Student ID card on a blue lanyard lost near the main gate.','sample_7.svg','2026-10-30','Main gate','ID number ends with 301','open','verified',NULL,NULL,'2026-10-30 07:34:53');
INSERT INTO "lost_items" VALUES(5,3,'Blue steel water bottle','Accessories','Blue steel water bottle with a small dent, lost near the sports ground.','sample_10.svg','2026-12-05','Sports ground','Cricket team sticker on the base','open','pending',NULL,NULL,'2026-12-05 07:34:53');
CREATE TABLE matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lost_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE CASCADE,
    found_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
    score REAL NOT NULL,
    review TEXT NOT NULL DEFAULT 'new' CHECK (review IN ('new', 'confirmed', 'dismissed')),   -- admin decision on the pair
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (lost_id, found_id)
);
INSERT INTO "matches" VALUES(1,1,1,6.85091622680269685e-01,'new','2026-12-09 07:34:53');
INSERT INTO "matches" VALUES(2,2,2,4.1832098012049268e-01,'new','2026-12-09 07:34:53');
INSERT INTO "matches" VALUES(3,4,5,7.82028961260695321e-01,'new','2026-12-09 07:34:53');
CREATE TABLE notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message TEXT NOT NULL,
    link TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO "notifications" VALUES(1,2,'Potential match (69%): your lost ''Black Casio digital wristwatch'' may match a found ''Casio black digital watch''.','/matches',0,'2026-12-09 07:34:53');
INSERT INTO "notifications" VALUES(2,3,'Potential match (69%): the found ''Casio black digital watch'' may match a lost ''Black Casio digital wristwatch''.','/matches',0,'2026-12-09 07:34:53');
INSERT INTO "notifications" VALUES(3,2,'Potential match (42%): your lost ''Black leather wallet'' may match a found ''Brown leather purse''.','/matches',0,'2026-12-09 07:34:53');
INSERT INTO "notifications" VALUES(4,4,'Potential match (42%): the found ''Brown leather purse'' may match a lost ''Black leather wallet''.','/matches',0,'2026-12-09 07:34:53');
INSERT INTO "notifications" VALUES(5,5,'Potential match (78%): your lost ''Student ID card with blue lanyard'' may match a found ''ID card on lanyard''.','/matches',0,'2026-12-09 07:34:53');
INSERT INTO "notifications" VALUES(6,2,'Potential match (78%): the found ''ID card on lanyard'' may match a lost ''Student ID card with blue lanyard''.','/matches',0,'2026-12-09 07:34:53');
CREATE TABLE password_resets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO "settings" VALUES('alert_threshold','0.30');
INSERT INTO "settings" VALUES('registration_open','1');
INSERT INTO "settings" VALUES('admin_contact','');
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    usn TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    semester INTEGER NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO "users" VALUES(1,'CampusFind Admin','ADMIN001','admin@campus.test','Computer Science & Engineering',1,'scrypt:32768:8:1$DeyNL5StpaYr5tjv$dfcbe036cc793453fba0d166699bbef4f50099f67157baad3bec92cc19bd3749a952bd1b6a235599198a7f03b9517b461174c070aed1c8e7bc35781525e4fcc4','admin',1,'2026-12-09 07:34:53');
INSERT INTO "users" VALUES(2,'Asha Rao','1CR25AI101','asha@campus.test','Artificial Intelligence & Machine Learning',3,'scrypt:32768:8:1$3cWNcHo9tq6H2ZNC$b59756f0f635e18ee98c62b657f8609239d263d2cb112112d635e8ec09722ddb021b12ba90868c210374ea82c417e5a6da189fba9c2fe150b870d28372d3cf95','user',1,'2026-12-09 07:34:53');
INSERT INTO "users" VALUES(3,'Ravi Kumar','1CR25AI102','ravi@campus.test','Artificial Intelligence & Machine Learning',3,'scrypt:32768:8:1$7md52IBcs9CmPBGa$d96348c219c2e2299569eafc94c608579784f9918fb11ba618ec915a5b247f6bc811025d3c976f403f227cd3a127300762ebf4e0b7ca1d7511c57e5550ee0a12','user',1,'2026-12-09 07:34:53');
INSERT INTO "users" VALUES(4,'Meera Nair','1CR25CS201','meera@campus.test','Computer Science & Engineering',5,'scrypt:32768:8:1$k87B2KsfKAucVaoi$6546a1a6138e89bf2d6f49786b3c96acbf4dfa2de24b19fb09034334807ab1389de4d5408c47ac7724243eaa96e4af5699ff80140c3a57e79951eef3c560f542','user',1,'2026-12-09 07:34:53');
INSERT INTO "users" VALUES(5,'Kiran Shetty','1CR24EC301','kiran@campus.test','Electronics & Communication',7,'scrypt:32768:8:1$LrOptytgeAgbdiaw$06db7d76ff0ffe326c340270ea095fd0fff7c6b5be2f6348f858c2b08eb6415898678d33d27a890bde686a8ed4a55bd88d7e54bf0d7ec194868303e45bba5c1b','user',1,'2026-12-09 07:34:53');
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('users',5);
INSERT INTO "sqlite_sequence" VALUES('lost_items',5);
INSERT INTO "sqlite_sequence" VALUES('item_status_history',12);
INSERT INTO "sqlite_sequence" VALUES('found_items',7);
INSERT INTO "sqlite_sequence" VALUES('matches',3);
INSERT INTO "sqlite_sequence" VALUES('notifications',6);
INSERT INTO "sqlite_sequence" VALUES('claims',3);
INSERT INTO "sqlite_sequence" VALUES('admin_activity',1);
COMMIT;
