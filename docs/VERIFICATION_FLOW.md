# Claim, verification and handover flow (3.0)

```
Lost report + found report  ->  matcher suggests a pair (text + photo + details)          both people notified automatically
Either person                ->  Contact Finder / Contact Owner  -> contact request -> accept / decline / reply -> in-app messages
Owner                        ->  Claim: explanation + private proof            (status CLAIM REQUESTED)
Finder                       ->  reads the proof next to their own private details; Accept or Decline
   Accept  -> claim approved, items HANDOVER PENDING, handover created (6-character code + QR shown to the OWNER only)
   Decline -> owner notified; owner may Dispute -> administrator decides (overturn or uphold)
At the meeting               ->  finder enters the owner's code (or scans the QR)  +  owner presses "I received my item"
Both confirmed               ->  item RETURNED; final date/time and the complete record stored automatically
```
**Administrator is needed only when** a claim is disputed, the item is marked valuable/sensitive or is in a configured category (default ID Cards, Electronics), more than one person claims the same item (all are escalated, one approved, the rest rejected automatically), or an account submits 4+ claims in 24 hours.

**Privacy:** the owner's proof is visible to the finder and administrators only; the finder's private details only to the finder; the code is visible only to the owner; unrelated users get 404 on claim and handover pages (administrators can open them; only the two participants can ever read messages); a match score never approves anything. The advisory proof-similarity number is shown to administrators only.

**Old workflow:** System Settings can switch back to 2.0 behaviour: administrator approves every report (`require_report_verification`) and every claim (`claim_mode = admin`). The match-pair confirmation tool (*AI Match Monitoring → Review & verify*) remains available to administrators.

Database: see `db.py`. Tables added in 3.0: `item_images`, `conversations`, `messages`, `handovers`, `handover_events`, `item_flags`. Older databases are upgraded automatically on start-up and every existing row is kept.
