# CampusFind 3.0: Setup and Demo Accounts

## Demo accounts (SAMPLE DATA ONLY: created by `python seed.py`)
| Type | Name | Email | USN / ID | Password |
|---|---|---|---|---|
| Administrator | CampusFind Admin | admin@campus.test | ADMIN001 | `Admin@123` |
| Student | Asha Rao | asha@campus.test | 1CR25AI101 | `Student@123` |
| Student | Ravi Kumar | ravi@campus.test | 1CR25AI102 | `Student@123` |
| Student | Meera Nair | meera@campus.test | 1CR25CS201 | `Student@123` |
| Student | Kiran Shetty | kiran@campus.test | 1CR24EC301 | `Student@123` |
| Faculty | Dr. Priya Menon | priya@campus.test | FAC-1021 | `Faculty@123` |
| Administrative staff | Suresh Gowda | suresh@campus.test | STF-2005 | `Staff@1234` |

Log in with e-mail or USN/ID. **Change or delete these before any real use.**

## What the sample data lets you try
| Scenario | Log in as | Where to look |
|---|---|---|
| Strong match with photos (watch, ~83%) | Asha | AI Match Suggestions → View Match |
| Accepted conversation + a message waiting | Asha / Ravi | Messages |
| Contact request waiting for a reply | Suresh | Messages → Accept / Decline |
| Claim waiting for the **finder's** review | Ravi | My Claims → Review claim |
| Handover pending with code and QR | Kiran (owner) / Asha (finder) | My Claims → Handover |
| Completed handover with full record | Kiran / Ravi | My Claims → Handover |
| Disputed claim for the administrator | Admin | Disputed Claims |
| Expired (CLOSED) report with Renew | Meera | My Reports |
| Colour mismatch lowers a score (wallet vs purse, ~34%) | Asha | AI Match Suggestions |

## Setup (Windows, VS Code terminal)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python seed.py
flask --app app run --debug
```
Open http://127.0.0.1:5000. To reset the demo: stop the server, delete the `instance` folder, run `python seed.py` again.
An existing 2.0 database in `instance/` is upgraded automatically the first time the app starts (nothing is deleted). Back it up first if you like.

## Optional: real AI image matching (CLIP)
```
pip install fastembed
python download_models.py          # one time, ~350 MB, needs internet
```
Restart the app. **System Settings → System status** should say *AI image matching (CLIP ViT-B/32)*. Models are stored in `instance/models` and the app then works offline. The web app **never downloads anything itself**; without the models it uses the basic colour/layout comparison and says so. To force a mode set `IMAGE_BACKEND` to `auto` (default), `clip`, `basic` or `off`.

## Optional: AI chatbot through the Claude API
Works without a key (rule-based). To use the API: `$env:ANTHROPIC_API_KEY = "your-key"` before starting. The chatbot never receives item data, private details or claims.

## Phones and the QR code
The QR code contains a link to this server. For a phone to open it, run `flask --app app run --host 0.0.0.0` and open the site through your computer's network address (for example `http://192.168.1.20:5000`) on both devices. The finder must be logged in; the 6-character code works everywhere.

## Other settings
`SECRET_KEY` (otherwise stored in `instance/secret.key`), `SESSION_COOKIE_SECURE=1` (HTTPS), `CAMPUSFIND_MODEL_DIR`. In **System Settings** an administrator can change: match-alert threshold, whether reports need approval, who reviews claims (finder or administrator), categories that always need an administrator, report expiry days, time zone, required e-mail domain, registration, and the chatbot contact message.

## Push to GitHub
```
git add -A
git commit -m "CampusFind 3.0: image matching, messaging, handover, roles, timestamps"
git push
```
