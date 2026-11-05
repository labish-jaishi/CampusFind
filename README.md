# CampusFind
**An AI-powered smart lost-and-found system for campuses**

| Team member | USN | Focus |
|---|---|---|
| Labish Jaishi | 1CR25AI053 | Coordination, backend integration, matching module |
| Gyandip Shah | 1CR25AI036 | Frontend, UI pages, forms, usability |
| Aejaz Ahmad Khan | 1AILAT004 | Database, testing, documentation, demo |

## What works (current prototype)
- Sign up / log in (hashed passwords, sessions), roles: user and admin
- Report **lost** or **found** items with validation and optional photo upload
- Browse, search and filter by keyword, kind, category, status
- **Smart matching**: TF-IDF + cosine similarity ranks possible matches (shown only to the reporter and admins)
- **Private claims**: claimant submits private proof; admin compares it with the finder's private details
- Admin dashboard: approve/reject claims, mark returned, delete reports; status history on every item

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py                                        # optional: sample data + demo accounts
flask --app app run --debug                           # open http://127.0.0.1:5000
```
Demo accounts (sample data only): `admin@campus.test / admin123`, `asha@campus.test / student123`, `ravi@campus.test / student123`.
Set `SECRET_KEY` in the environment for anything beyond a demo.

## Run tests and matcher evaluation
```bash
python -m pytest -q                  # 19 tests
python evaluation/evaluate.py        # top-1 / top-3 accuracy on labeled sample pairs
```

## Project structure
```
app.py          Flask app factory, routes, validation, access control
db.py           SQLite schema + per-request connection + status log
matcher.py      TF-IDF / cosine-similarity ranking (the AI component)
seed.py         Labeled SAMPLE data for demos
templates/      Jinja2 pages        static/  CSS and uploads
tests/          pytest suites (matcher, app workflows, evaluation)
evaluation/     Labeled lost/found pairs + evaluate.py
docs/           Review decks and progress documentation
```

## Security
CSRF tokens on every form, hashed passwords, parameterised SQL, random persistent secret key, HttpOnly + SameSite cookies, strict security headers (CSP, nosniff, frame deny), upload allow-list and size limit, role checks on admin routes.

## Privacy design
Public pages never show `private_details` or claim proof. Those are visible only to the reporter and admins. The matcher suggests candidates; humans (claim proof + admin review) decide ownership.

## Known limitations / planned work
No email notifications; no image similarity; SQLite and the Flask dev server are for prototype use only; match quality has only been measured on a small hand-written set. See `docs/REVIEW2_PROGRESS.md`.
