> Updated for CampusFind 3.0: see docs/UPGRADE_NOTES.md and docs/FEATURES_AND_CONFIG.md. The text below describes the 2.0 review submission.

> **Note:** this report describes the prototype as of the final review (26 tests, five database tables). CampusFind 2.0 (see `docs/UPGRADE_NOTES.md`) extends it.

# CampusFind: Final Project Report

## 1. Problem and objectives
Lost-and-found on campuses runs through notice boards and chat groups: reports are scattered, hard to search, and items can be handed over without checking ownership.
**Objectives:** (1) one place to report and search lost/found items, (2) automatic match suggestions, (3) verified handover, (4) a secure, tested, documented system.

## 2. System overview
| Module | File | Purpose |
|---|---|---|
| Web app / routes | `app.py` | Pages, validation, sessions, roles, CSRF, security headers |
| Data layer | `db.py` | SQLite schema (users, items, claims, notifications, history) |
| Matcher | `matcher.py` | Hybrid TF-IDF similarity + synonym normalisation |
| Match service | `matching_service.py` | Candidate search with metadata filters; match alerts |
| Templates / static | `templates/`, `static/` | Pages, styling, small confirm script |
| Tests / evaluation | `tests/`, `evaluation/` | 26 automated tests; labeled matching datasets |

## 3. Features
Accounts and admin role; lost/found reports with photo; search and filters; ranked match suggestions (visible to the reporter and admins only); **match alerts** for both owners when a strong match (>= 30%) is reported; private claim proof with admin approval; mark returned; status history; login rate limiting.

## 4. Matching method
Score = 0.6 x word-level TF-IDF cosine (unigrams + bigrams, stop-words removed) + 0.4 x character n-gram (3 to 5) TF-IDF cosine. A small campus synonym list (glasses/spectacles, flask/bottle, purse/wallet, ...) and plural stripping normalise the text first. Candidates are filtered by category, open status and date (a found item cannot predate the loss) before ranking. The matcher only ranks: ownership needs claim proof and admin approval.

## 5. Testing and results
**Automated tests:** 26 pytest tests cover matcher behaviour (ranking, threshold, synonyms, typos), registration/login, report validation, search, privacy of private details, the claim to approval to returned workflow, match alerts, admin access control, CSRF rejection, security headers and login rate limiting. All pass.

**Matching evaluation** (each lost report ranked against every found report, no category filter):

| Dataset | Matcher | Lost reports | Candidates | Top-1 | Top-3 |
|---|---|---|---|---|---|
| Sample (similar wording) | Baseline (word TF-IDF) | 10 | 10 | 100% | 100% |
| Sample (similar wording) | Final (hybrid) | 10 | 10 | 100% | 100% |
| Hard (different wording, look-alike distractors) | Baseline | 12 | 20 | 83% | 100% |
| Hard (different wording, look-alike distractors) | Final (hybrid) | 12 | 20 | 92% | 100% |

**How to read this honestly:** both datasets were written by the team, not collected from real users, and the synonym list was written with common campus items in mind, so the improvement on the hard set is partly expected. The hard set is small (12 pairs), so one pair changes the percentage by about 8 points. These numbers show the matcher works on realistic examples; they are not a claim of real-world accuracy.

## 6. Security
Hashed passwords; parameterised SQL; per-session CSRF tokens on every POST; HttpOnly + SameSite cookies; random persistent secret key; security headers (CSP, nosniff, frame deny); upload allow-list, random names and size limit; role checks on admin routes; login rate limiting (5 failures per 5 minutes per account and address).

## 7. Challenges and solutions
| Challenge | Solution |
|---|---|
| Private details leaking on public pages | Separate private fields shown only to reporter and admin; tested |
| Different wording for the same item | Synonym list + character n-grams |
| Weak scores on very small text | Title weighting, bigrams, thresholds, metadata filters first |
| False matches and false claims | Matcher only ranks; proof + admin approval |
| Forged requests, brute-force logins, unsafe uploads | CSRF tokens, rate limiting, upload checks |

## 8. Limitations and future work
Matching is text-only (no image similarity); synonyms are a fixed list (sentence embeddings would generalise better); alerts are in-app only (no email/SMS); SQLite and the Flask development server suit a prototype, not a large deployment (next: a production server, HTTPS and a hosted database); no usability study with real users yet, and the matcher needs evaluation on real reports.

## 9. How to run
See `README.md`. Demo accounts: `admin@campus.test / admin123`, `asha@campus.test / student123`, `ravi@campus.test / student123` (sample data only; change before real use).
