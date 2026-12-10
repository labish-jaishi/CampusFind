# CampusFind 3.0
**Lost Today, Found Tomorrow — Powered by AI.**
An AI-assisted lost-and-found platform for colleges (Flask + SQLite). Students, faculty and administrative staff report lost and found items; the system suggests matches from **text and photographs**, notifies both people automatically, lets them talk in-app, and finishes with a one-time ownership check and a **code/QR handover** that records the exact return date and time.

> A similarity score only **suggests** a match. It never decides ownership.

## What is new in 3.0 (everything from 2.0 is kept)
| Area | What you get |
|---|---|
| **Users** | Student / Faculty / Administrative-staff accounts (USN or employee ID), optional profile picture, edit profile, change password, personal history. Administrator permission is given only by an administrator, never by registering. |
| **AI image matching** | Photo-to-photo similarity combined with the text score, category, colour, brand, location and date. Uses **CLIP** when installed; otherwise a clearly-labelled basic colour/layout comparison; or off. The page always says which method produced the number. |
| **Automatic communication** | Both people are notified when a match appears. Contact Finder / Contact Owner sends a contact request; the other person accepts, declines or replies. In-app messages, unread counters, no e-mail/SMS service needed. Contact details are shared only if a person chooses to. |
| **Exact date and time** | Server-side UTC timestamps for report, update, claim, handover and return; shown in the institution time zone (default Asia/Kolkata) as `Reported on: 08 December 2026 · Time: 03:45 PM`. The date the item was lost/found is kept separately. |
| **One-time ownership + handover** | Owner submits private proof → **the finder reviews it** → owner shows a 6-character code / QR → finder confirms → owner confirms → item is `RETURNED` with a full record. Administrators only see disputes, valuable items, several competing claims or suspicious activity. |
| **Campus locations** | Location type, building, floor, room and specific place; location filters; schematic campus map with live counts. |
| **AI photo description** | Upload a photo → suggested description you can edit (colour always; object type with CLIP). Never invents brands or serial numbers. |
| **Status tracking** | LOST · FOUND · POSSIBLE MATCH · CLAIM REQUESTED · HANDOVER PENDING · RETURNED · RECOVERED · CLOSED, with a timestamped timeline on every report. |
| **Dashboards** | Student/faculty dashboard (stats, ALL/LOST/FOUND/MATCHED/RETURNED tabs, photos, AI-recommended matches, notifications). Admin dashboard (users by type, matching statistics, frequent categories and places, recent activity, disputes). |
| **Extras** | Duplicate-report warnings (live + on submit), automatic expiry with renewal, search suggestions, inappropriate-report flags and hide/restore, CSV exports, updated chatbot. |

Full feature list and the configuration each feature needs: **docs/FEATURES_AND_CONFIG.md**. Setup and demo accounts: **SETUP_AND_DEMO_ACCOUNTS.md**. Screenshots: **docs/screenshots/**.

## How the match score works
```
text   = 0.6 x word TF-IDF + 0.4 x character n-grams            (unchanged from 2.0, with the campus synonym list)
image  = best CLIP (or basic) similarity between any photo of the lost report and any photo of the found report
content = (1 - w) x text + w x image            w = 0.5 CLIP | 0.2 basic | 0 when a photo is missing or image matching is off
overall = content + small bounded adjustments:   category -0.15 if different;  colour +0.05 / -0.10;  brand +0.05 / -0.10;
                                                 location +0.03 / -0.03;  date +0.02 ... -0.06
levels: 80-100% Very Strong · 60-79% Strong · 30-59% Possible · below 30% Low        alerts to both owners from 30% (configurable)
```
The adjustments are deliberately small so that a shared location can never turn a poor description into a strong match. The image-score calibration constants are hand-set (see `imaging.CALIBRATION`); tune them if you collect real photo pairs.

## Project structure
```
app.py                 app factory, security (CSRF, headers), filters, campus map, error pages
auth.py                register (3 user types), login, password reset, profile + avatar
student.py             dashboard, reporting (multi-photo, duplicates), browse, match page, claims, notifications
messaging.py           contact requests and in-app messages
handover.py            finder claim review, disputes, code/QR handover
api.py                 JSON helpers: photo description, search suggestions, duplicate check
admin.py               dashboard, moderation, disputes, users, activity, CSV exports, settings
imaging.py             image embeddings (CLIP / basic / off), image similarity, photo description
matcher.py             text matcher (TF-IDF + n-grams), match levels
matching_service.py    candidate search, combined scoring, stored matches, automatic alerts, duplicates
claims_service.py      claim flags, approval, handover creation and completion
items_service.py       create/update reports and photos      lifecycle.py   expiry and renewal
status.py              derived item statuses                 timeutil.py    UTC storage, local display
campus.py              location lists, campus map layout     chatbot.py     assistant (Claude API or rules)
db.py                  schema, automatic migration of older databases
download_models.py     one-time CLIP download (optional)     seed.py        sample data
tests/  evaluation/  docs/  templates/  static/
```

## Security
Password hashing · CSRF on every POST (forms, chat and the JSON endpoints) · HttpOnly/SameSite cookies · parameterised SQL with whitelisted table names · server-side validation · image uploads checked by extension **and** file signature, per-photo 4 MB limit, random names · login rate limiting · role-based authorisation (404 for unrelated users so private records cannot even be confirmed to exist) · private details and claim proof stored separately and shown only to the owner of the report, the reviewing finder and administrators · e-mail, phone and USN never shown publicly · public timelines show first names only · handover code attempts limited · security headers (CSP, nosniff, frame deny).

## Tests
```
python -m pytest -q          # 124 tests: the 58 from 2.0 (unchanged) + 66 for 3.0
python evaluation/evaluate.py
```
New tests cover roles, reporting and photos, text and image matching, the CLIP code path (with a stand-in model), notifications, messages, ownership claims, handover (code and QR), timestamps, statuses, expiry, duplicates, administrator permissions, privacy/XSS/CSRF, and the upgrade of a real 2.0 database.

## Honest limitations
* **CLIP could not be run with real model weights while building this version** (the build environment could not reach the model host). The CLIP code path is tested with a stand-in model, so it is verified for storage, scoring and wiring but **not** for real-world accuracy. Run `python download_models.py` on your machine and check **System Settings → System status** shows "AI image matching (CLIP ViT-B/32)". If it does not, the app tells you why and keeps working with the basic comparison.
* The basic comparison is **not AI**: it sees colour and rough shape only.
* Sample photographs in the demo are drawn illustrations, not real photos. No labelled real-photo dataset exists yet, so image-match accuracy has not been measured.
* The campus map is schematic (edit `campus.py`), not a surveyed map.
* In-app notifications only (no e-mail/SMS). SQLite and the Flask development server are prototype-grade. No usability study with real users yet.
