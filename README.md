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
- **Smart matching**: hybrid TF-IDF (word + character n-gram) similarity with a campus synonym list ranks possible matches (shown only to the reporter and admins)
- **Match alerts**: both owners are notified in-app when a strong match is reported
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
python -m pytest -q                  # 26 tests
python evaluation/evaluate.py        # baseline vs final matcher on two labeled datasets
```

## Project structure
```
app.py          Flask app factory, routes, validation, access control
db.py           SQLite schema + per-request connection + status log
matcher.py      Hybrid TF-IDF ranking + synonym normalisation (the AI component)
matching_service.py  Candidate search with metadata filters; match alerts
seed.py         Labeled SAMPLE data for demos
templates/      Jinja2 pages        static/  CSS and uploads
tests/          pytest suites (matcher, app workflows, evaluation)
evaluation/     Labeled lost/found pairs + evaluate.py
docs/           Review decks and progress documentation
```

## Security
CSRF tokens on every form, hashed passwords, login rate limiting, parameterised SQL, random persistent secret key, HttpOnly + SameSite cookies, strict security headers (CSP, nosniff, frame deny), upload allow-list and size limit, role checks on admin routes.

## Privacy design
Public pages never show `private_details` or claim proof. Those are visible only to the reporter and admins. The matcher suggests candidates; humans (claim proof + admin review) decide ownership.

## Documentation
`docs/FINAL_REPORT.md` (report, results, limitations), `docs/USER_MANUAL.md`, `docs/REVIEW2_PROGRESS.md`, `docs/VIVA_PREP.md`.

## Known limitations
Text-only matching (no image similarity), fixed synonym list, in-app alerts only, SQLite + development server for prototype use, and matching evaluated only on small team-written datasets. See `docs/FINAL_REPORT.md`.
