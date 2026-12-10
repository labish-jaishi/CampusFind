# Viva prep: be ready to explain your part

**Everyone:** What problem does CampusFind solve? Walk through report → match → claim → return. Why Flask + SQLite? Why must humans confirm matches?

**Labish (backend + matching):** `app.py` routes and decorators (`login_required`, `admin_required`); app-factory pattern; how `rank_matches` works (TF-IDF → vectors → cosine similarity); why title is repeated, why a threshold, why metadata filters first; why matching is shown only to the reporter/admin.

**Gyandip (frontend):** Jinja templates (`base.html` inheritance, `_card.html` include); forms and client-side `required`/`max` date; search/filter form; how private details are hidden in `item_detail.html` with `can_see_private`.

**Aejaz (database, testing, docs):** the 4 tables and foreign keys in `db.py`; why `CHECK` constraints and parameterised queries; what each test file covers; how `evaluate.py` computes Top-1/Top-3 and why the result is only a sanity check; the testing and timeline sections of `REVIEW2_PROGRESS.md`.

**Likely questions:** What if two descriptions use different words (synonyms)? → limitation of TF-IDF; future: embeddings. How do you stop false claims? → private proof + admin review. Is it secure? → hashed passwords, parameterised SQL, upload checks; CSRF tokens, security headers and a random secret key are in place; rate-limiting and HTTPS are not. What would you do with more time? → image similarity, email alerts, deployment.


**New for the final review:** Explain the hybrid score (0.6 word TF-IDF + 0.4 character n-grams) and why; how `matching_service.py` filters by category/date before ranking; how match alerts are created (both owners, threshold 30%); how login rate limiting works; and read the honesty note in section 5 of `docs/FINAL_REPORT.md` about the small, team-written datasets.


## CampusFind 3.0 additions: questions to prepare
* **How does image matching work?** Each photo becomes an embedding vector (CLIP ViT-B/32 when installed: a neural network trained on image-text pairs; otherwise a colour-histogram + shape descriptor). Similarity = cosine of the vectors, rescaled to 0-1 (`imaging.CALIBRATION`), best pair across all photos. Blended with text similarity (`matching_service.score_pair`).
* **Why not trust the score?** It is a suggestion. Ownership needs private proof reviewed by the finder and a confirmed handover.
* **What happens without CLIP?** The page says "Basic colour and layout comparison (not AI)". Nothing pretends to be AI. Be ready to say that CLIP was not run with real weights during development; only the integration was tested with a stand-in.
* **Why are metadata adjustments small and bounded?** So a shared location or date cannot create a strong match from weak content.
* **How is privacy protected?** Separate private fields; 404 for unrelated users; first names on public timelines; contact details only if voluntarily shared; code visible only to the owner; no external services.
* **Why store UTC?** One unambiguous clock on the server; display converts to the institution time zone, so the same record is correct everywhere.
* **How was the old database kept?** `db._migrate` adds columns/tables idempotently and is tested against a real 2.0 database.
* **Why can the finder approve claims?** The finder holds the item and the private details; administrators handle only disputes, valuables, conflicts and suspicious activity. The old admin-approves-everything mode is one setting away.
* **Limitations to admit:** no real-photo accuracy study; hand-set calibration constants; schematic map; SQLite + dev server; no e-mail/SMS.
