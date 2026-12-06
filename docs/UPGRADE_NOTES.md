# CampusFind 2.0: what changed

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
