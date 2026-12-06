# CampusFind
**Lost Today, Found Tomorrow — Powered by AI.**
An AI-powered lost-and-found management system for colleges: structured reports, hybrid text matching, in-app alerts, a claim and ownership-verification workflow, administrator dashboards and an AI chat assistant.

## Features
- **Landing page** (home, how it works, features, about), responsive navy/white/light-blue design
- **Accounts:** register with name, USN/ID, college e-mail, department, semester; login by e-mail or USN; forgot/reset password; profile; roles (student / administrator)
- **Student dashboard:** stats, report lost/found (image upload and private details), browse with filters (keyword, category, location, date range, status), my reports, AI match suggestions, my claims, notifications, chatbot, profile
- **AI matching:** `score = 0.6 x word TF-IDF + 0.4 x character n-gram`, campus synonym dictionary, plural normalisation, category and date filters; levels Very Strong (80-100%), Strong (60-79%), Possible (30-59%), Low (<30%); alerts for both owners at 30% or more (configurable)
- **Claims:** explanation and private proof; the administrator compares it with the finder's private details (advisory similarity shown to admins only); approve / reject / mark returned; never automatic
- **Admin dashboard:** statistics, five charts, manage students, lost and found items, match monitoring, claims, ownership verification, analytics with CSV report, system settings and activity log
- **AI chatbot:** floating assistant with chat history, suggestions and typing indicator; Claude API when `ANTHROPIC_API_KEY` is set, otherwise a rule-based fallback. It cannot see private data, approve claims or perform actions

## Quick start
See **SETUP_AND_DEMO_ACCOUNTS.md** for setup steps and demo credentials.

## Project structure
```
app.py              app factory, security (CSRF, headers), error pages
auth.py             register, login, rate limit, password reset, profile
student.py          dashboard, reporting, browse, matches, claims, notifications
admin.py            admin dashboard, claim verification, analytics, settings
chat.py, chatbot.py chat endpoints; API + rule-based assistant
matcher.py          hybrid TF-IDF matcher, synonyms, match levels
matching_service.py candidate search, stored matches, alerts
db.py               SQLite schema (users, lost_items, found_items, matches, claims, notifications,
                    admin_activity, item_status_history + settings, password_resets, chat_messages)
helpers.py          validation, image checks, decorators
templates/, static/ Jinja2 pages, CSS, JavaScript
tests/, evaluation/ pytest suites and labeled matching datasets
docs/               reports, manual, presentations
```

## Security
Password hashing; CSRF tokens (forms and chat); HttpOnly + SameSite cookies (Secure over HTTPS); parameterised SQL with whitelisted table names; input validation; image uploads checked by extension **and** file signature, random names, 4 MB limit; login rate limiting; role-based admin authorisation; private details stored separately and shown only to the reporter and administrators; security headers (CSP, nosniff, frame deny); reset tokens stored hashed and expiring.

## Tests and evaluation
```
python -m pytest -q                 # 42 tests
python evaluation/evaluate.py       # baseline vs final matcher on two labeled datasets
```
The matching datasets are small and written by the team, so results are indicative only.

## Known limitations
Text-only matching (images are stored, not compared); fixed synonym list; in-app notifications only (the reset link is shown on screen in demo mode because no e-mail server is configured); SQLite and the Flask development server are for prototype use; no usability study with real users yet.
