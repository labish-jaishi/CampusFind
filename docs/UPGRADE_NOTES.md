# CampusFind 3.0: what changed

See **README.md** (overview) and **docs/FEATURES_AND_CONFIG.md** (feature-by-feature status, configuration, behaviour changes).

| Area | 2.0 | 3.0 |
|---|---|---|
| Users | students + administrator | student / faculty / administrative staff (+ administrator permission), avatar, personal history |
| Matching | text only (TF-IDF + n-grams) | text + photo similarity (CLIP or basic) + category/colour/brand/location/date; breakdown bars; honest labels |
| Communication | one-way notification | automatic alerts to both people, contact requests, in-app messages, optional sharing of contact details |
| Time | one `created_at` | event date/time, submitted, updated, claim, handover and return times; institution time zone |
| Claims | every claim reviewed by an administrator | finder reviews; code/QR handover confirmed by both; administrator only for disputes, valuables, conflicts, suspicious activity |
| Reports | one photo, free-text location | up to 4 photos, location type/building/floor/room, colour, brand, time, AI description, duplicate warnings |
| Status | open / claimed / returned | LOST, FOUND, POSSIBLE MATCH, CLAIM REQUESTED, HANDOVER PENDING, RETURNED, RECOVERED, CLOSED + timeline |
| Admin | verify every report and claim | statistics, disputes, moderation, users, activity history, CSV exports, settings (workflow, expiry, time zone) |
| Database | 11 tables | + item_images, conversations, messages, handovers, handover_events, item_flags; extra columns added to existing tables automatically |
| Tests | 58 (49 app, 7 matcher, 2 evaluation) | 124 |

The review decks and VTU report describe earlier versions; update their numbers and screenshots before submitting them for 3.0.

---
# Earlier notes (2.0)

| Area | Before (final-review prototype) | CampusFind 2.0 |
|---|---|---|
| Database | 5 tables (users, items, claims, notifications, history) | 8 spec tables (users, lost_items, found_items, matches, claims, notifications, admin_activity, item_status_history) + settings, password_resets, chat_messages |
| Users | name, e-mail | name, USN/ID, college e-mail, department, semester; login by e-mail or USN; password reset; profile |
| Interface | simple pages | landing page, student and admin dashboards with sidebar, charts, responsive design |
| Matching | hybrid TF-IDF, alerts at 30% | same algorithm; stored matches, four match levels, configurable threshold, match monitoring |
| Claims | proof + admin approval | explanation + proof, linked lost report, advisory proof similarity (admin only), approve / reject / returned |
| Assistant | none | floating CampusFind AI Assistant (Claude API or rule-based fallback) with safety guards |
| Admin | claims and reports | statistics, 5 charts, students, items, matches, claims, analytics + CSV, settings, activity log |
| Tests | 26 | 42 (33 application, 7 matcher, 2 evaluation) |

The review decks and VTU report describe the earlier prototype; update their numbers (tests, tables, features) before submitting them for CampusFind 2.0.


## Dashboard and reporting upgrade
- Student and admin dashboards: photo feed of the latest lost and found reports (All / Lost / Found tabs, NEW badge for the last 24 h, category icon when no photo).
- After reporting, the student returns to the dashboard where the new item is already listed.
- Edit open reports (including photo replace / remove); uploaded files are deleted when a report is withdrawn or removed by an admin.
- Browse Items now has Found / Lost tabs (lost items require login); new lost-item detail page with "I found this item" notification to the owner.
- "I got it back" closes a lost report as recovered; landing page shows recently found items; seed.py creates sample photos.
- 7 new tests (49 total).
