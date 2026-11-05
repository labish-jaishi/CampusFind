# CampusFind: Review 2 (Implementation & Midway Progress)

## 1. Core functionality implemented
Registration/login, lost & found reporting with validation and photo upload, search/filter, TF-IDF match ranking, private claim workflow, admin review dashboard, status history. (See README.)

## 2. Demo script (about 5 minutes)
1. `python seed.py`, then start the app. Open the home page (counts + recent reports).
2. Log in as **asha@campus.test**: open her lost "Black leather wallet" → **Possible matches** shows the found wallet with a similarity bar.
3. Show the found wallet's page as a **logged-out visitor**: private details are not visible.
4. Log in as **asha** → claim the found wallet with proof ("metro pass and Canara Bank card").
5. Log in as **admin@campus.test** → Admin: compare claim proof with the finder's private details → **Approve** → **Mark returned**.
6. Open the item page: status history shows every step.
7. Terminal: `python -m pytest -q` and `python evaluation/evaluate.py`.

## 3. Code quality, structure, documentation
Small modules with one job each (routes / database / matcher), app-factory pattern so tests use an isolated database, parameterised SQL everywhere (no string-built values), password hashing, `secure_filename` + extension allow-list + size limit for uploads, role-based access checks, README + this document, and a Git history.

## 4. Challenges and solutions
| Challenge | Solution |
|---|---|
| Public listings could leak details used to verify ownership | Separate `private_details` / claim `proof` fields, shown only to the reporter and admins; covered by tests |
| TF-IDF on a very small corpus gives weak IDF values | Title repeated for weight, bigrams, stop-word removal, similarity threshold, and metadata filters (category, open status, found-date not before lost-date) before ranking |
| False matches / false claims | Matcher only ranks; ownership needs claim proof and admin approval |
| Forged form submissions (CSRF) | Per-session token required on every POST; test confirms requests without it are rejected |
| Unsafe file uploads | Extension allow-list, random filenames, 4 MB limit |
| Two people claiming one item | One pending claim per user per item; approving one auto-rejects the rest |

## 5. Testing approach and preliminary results
- **Automated tests (pytest, 19):** matcher ranking/threshold/edge cases; registration and login; report validation (future date, short fields, bad category, bad upload type); search filters; privacy of private details; full claim → approve → returned flow; admin access control (403 for non-admins); CSRF rejection; security headers.
- **Matcher evaluation:** 10 hand-written lost/found pairs, each lost report ranked against all 10 found reports (no category filter). Result on this set: **Top-1 100%, Top-3 100%**.
- **Honest caveat:** the pairs were written by the team with overlapping wording, so this is an optimistic sanity check, not a real accuracy claim. Next step: collect harder real descriptions (different wording, vague text) and re-measure.
- **Still to do:** usability feedback from a small group of test users (planned in Review 1).

## 6. Alignment with timeline
| Review 1 plan | Status |
|---|---|
| Review 2: core website, database, reporting workflow | **Done** |
| Review 3: matching, testing, refinements, documentation | Matching and first tests **pulled forward**; documentation started |
| Remaining for Review 3 / exhibitions | Harder evaluation data, usability feedback, optional email notifications and image similarity, deployment |

Adjustment: matching moved earlier because it was needed to demonstrate the claim workflow; image similarity stays optional.

## 7. Documentation and repository
All code, decks (`docs/`) and documents live in the GitHub repository; commits should be made by each team member for their own part.
