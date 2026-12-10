# CampusFind 3.0: implemented features and what each one needs

Status words: **Done** = implemented, connected to the database and covered by automated tests. **Done (see note)** = works, with the limitation stated.

## 1. Features, in the order of the upgrade brief
| # | Requirement | Status | Notes |
|---|---|---|---|
| 1 | Student, faculty, administrative-staff accounts; USN/employee ID; department; optional profile picture; edit profile; change password; personal history and notifications | Done | Administrator permission is given only by an administrator (Manage Users). No approval step at registration. Optional required e-mail domain in System Settings. |
| 2 | AI image matching combined with text, category, colour, brand, location, date; bars; four levels; honest fallback; suggestion only | Done (see note) | **CLIP path tested with a stand-in model only** (real weights could not be downloaded in the build environment). Basic fallback is real but not AI and is labelled everywhere. Image weight 0.5 (CLIP) / 0.2 (basic). Cross-category suggestions only with CLIP and a very similar photo. |
| 3 | Automatic notifications; notifications page; unread counter; mark read; Contact Finder/Owner; contact request status; messages and history; privacy | Done | Exact wording from the brief is used for both people. Voluntary "share my contact details" inside a conversation. Conversations are readable by the two participants only (not even administrators). Rate limit: 10 messages/minute. |
| 4 | Timestamps: event date/time, submission, last update, claim, handover, return; local time zone | Done | Stored as UTC by the server; shown in the institution time zone (default Asia/Kolkata, changeable). Shown in item details, dashboards, notifications, messages, admin pages and timelines. Event date is separate from report date. |
| 5 | One-time ownership verification and handover | Done | Finder reviews the claim; 6-character code + QR; both confirm; automatic RETURNED. Admin only for disputes, valuable/sensitive items (checkbox or configured categories), several claims on one item, or 4+ claims by one account in 24 h. |
| 6 | Campus locations, building/floor/room, filters, optional map | Done (see note) | Map is a schematic you edit in `campus.py`, not a surveyed map. |
| 7 | AI photo description generator | Done (see note) | Colour is always detected. Object type needs CLIP (zero-shot over a fixed list of ~34 object types). Editable; no brand or serial guessing. |
| 8 | Improved reporting forms | Done | All requested fields, up to 4 photos with preview, validation, duplicate warnings, private details kept separate. |
| 9 | Smart statuses and timeline | Done | The eight statuses are derived; stored statuses stay open/claimed/returned so old data keeps working. |
| 10 | Student/faculty dashboard | Done | ALL / LOST / FOUND / MATCHED / RETURNED tabs; responsive. |
| 11 | Admin dashboard and tools | Done | Users by type, matching statistics, frequent categories/places, disputes, activity history, hide/restore and flag handling, role and account management, CSV exports (statistics only). |
| 12 | Chatbot | Done | Answers all seven example questions; guards against revealing private data or deciding ownership. Claude API optional. |
| 13A | Duplicate detection | Done | Live warning while typing and a check on submit ("submit anyway" available). |
| 13B | QR handover | Done | QR is verified to decode to the confirmation link. |
| 13C | Automatic expiration + renewal | Done | Default 60 days; 0 = never; checked at most every 10 minutes when dashboards/browse load, or via "Run expiry now". No background scheduler is needed. |
| 13D | Search suggestions | Done | Categories, places and keywords from public titles only. |
| 13E | AI analytics | Done (see note) | Descriptive statistics (most-lost categories/places, busiest weekday). They are counts, not predictions. |
| 13F | Responsive design | Done | Checked at 390 px (phone) and 1280 px (desktop) in a real browser. |
| 14 | Navy/white/light-blue SaaS look | Done | Same design language as 2.0, extended. |
| 15 | Database and security | Done | Migration of an existing 2.0 database is tested with a real 2.0 database (all rows kept). |

## 2. Needs external keys, downloads or configuration
| Feature | Needs | Without it |
|---|---|---|
| Real AI image matching and object recognition in photo descriptions | `pip install fastembed` + `python download_models.py` (one-time ~350 MB download). No API key. | Basic colour/layout comparison (labelled "not AI"), colour-only description. Or set `IMAGE_BACKEND=off`. |
| Claude-powered chatbot answers | `ANTHROPIC_API_KEY` (paid API) | Rule-based chatbot, fully working. |
| QR scanning from a phone | Server reachable from the phone (same Wi-Fi + `--host 0.0.0.0`, or deployment); finder logged in | Use the 6-character code. |
| E-mail or SMS notifications | Not included (the brief asked for no paid SMS) | In-app notifications work with no external service. |
| Production deployment | A WSGI server (e.g. waitress/gunicorn), HTTPS, `SESSION_COOKIE_SECURE=1` | Flask development server (prototype only). |

## 3. Behaviour that changed from 2.0 (and how to get the old behaviour back)
| Change | Old behaviour setting |
|---|---|
| New reports go live and are matched immediately | System Settings → "Administrator must approve every new report" |
| The finder reviews ownership claims; administrators only handle flagged/disputed ones | System Settings → "Who reviews ownership claims?" → administrator |
| Lowest match level is named "Low Match" (was "Low Similarity") | n/a |
| Other people appear by first name on public timelines (stored notes keep full names for the audit trail; administrators see them) | n/a |
| Upload limit is per photo (4 MB, up to 4 photos) instead of 4 MB total | n/a |
The 58 tests from 2.0 are unchanged and still pass: they run with the two old settings switched on.
