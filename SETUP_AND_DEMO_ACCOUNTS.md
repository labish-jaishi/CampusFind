# CampusFind: Setup and Demo Accounts

## Demo accounts (SAMPLE DATA ONLY: created by `python seed.py`)
| Role | Name | Email | USN / ID | Password |
|---|---|---|---|---|
| Administrator | CampusFind Admin | admin@campus.test | ADMIN001 | `Admin@123` |
| Student | Asha Rao | asha@campus.test | 1CR25AI101 | `Student@123` |
| Student | Ravi Kumar | ravi@campus.test | 1CR25AI102 | `Student@123` |
| Student | Meera Nair | meera@campus.test | 1CR25CS201 | `Student@123` |
| Student | Kiran Shetty | kiran@campus.test | 1CR24EC301 | `Student@123` |

Log in with either the e-mail or the USN. **These are demonstration credentials. Delete the database or change the passwords before any real use.**

## Sample records
`seed.py` creates 4 lost and 6 found sample reports (marked "Sample report ... (seed data)" in their history) with three sample claims (pending, approved, returned) so every dashboard and chart has data. Demo match to try: Asha's lost "Black Casio digital wristwatch" and Ravi's found "Casio black digital watch" (about 69%, Strong Match).

## Setup (Windows, VS Code terminal)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python seed.py
flask --app app run --debug
```
Open http://127.0.0.1:5000. To reset the demo data: stop the server, delete the `instance` folder, run `python seed.py` again.

## Optional: AI chatbot through the Claude API
Without a key the chatbot uses its built-in rule-based answers (fully working). To use the API, set a key before starting the server:
```
$env:ANTHROPIC_API_KEY = "your-key"        # PowerShell
```
The model can be changed with `CHATBOT_MODEL`. The chatbot never receives item data, private details or claims; it only has the system documentation.

## Other settings
`SECRET_KEY` (optional; otherwise a random key is stored in `instance/secret.key`), `SESSION_COOKIE_SECURE=1` (when served over HTTPS). Administrators can change the match-alert threshold, registration and the contact message in **System Settings**.
