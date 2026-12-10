"""CampusFind AI Assistant.

* If ANTHROPIC_API_KEY is set, replies come from the Claude API using a documentation-only system prompt.
* Otherwise (or if the API call fails) a rule-based fallback answers from the project documentation.
Neither path ever receives item data, private details or claim information, so the bot cannot leak them,
approve claims, or claim to have performed actions.
"""
import json
import os
import re
import urllib.request

WELCOME = ("Hello! Welcome to CampusFind AI Assistant. I can help you report lost or found items, understand match results, contact the finder or owner, "
           "claim an item and confirm that it was returned.")
SUGGESTIONS = ["How do I report a lost item?", "I found a wallet. How can I report it?", "How can I contact the finder?", "How do I claim an item?",
               "How do I check possible matches?", "Where can I see my notifications?", "How can I confirm an item has been returned?", "How does AI matching work?"]

SYSTEM_PROMPT = """You are CampusFind AI Assistant, a helpful guide for students, faculty and staff using CampusFind, a campus lost-and-found website.
Facts about the system:
- Students, faculty members and administrative staff register with a college e-mail and a USN or employee ID; no administrator approval is needed.
- 'Report Lost Item' / 'Report Found Item': name, category, description, colour, brand, location type, building, floor, room, date, approximate time, up to 4 photos, and private details. A photo can suggest a description that you may edit. Private details are never shown publicly and are used only to verify ownership.
- Matching: text similarity (60% word TF-IDF + 40% character n-grams) is combined with photo similarity when both reports have photos (AI image model CLIP when installed on the server, otherwise a basic colour comparison), and category, colour, brand, location and date adjust the score slightly. Levels: 80-100% Very Strong, 60-79% Strong, 30-59% Possible, below 30% Low. Both people are notified automatically at 30% or more.
- A match is only a suggestion. Open the match page (Notifications or AI Match Suggestions) to see text, image, category and location similarity. Use 'Contact Finder' / 'Contact Owner' to send a short in-app message; the other person can accept, decline or reply. Contact details are never shown unless a person chooses to share them.
- To claim an item: open the found item, submit an explanation and private proof. The finder reviews it securely; administrators only step in for disputes, valuable items, several claims or suspicious activity. After acceptance, the owner shows a handover code or QR code, the finder confirms with it, the owner confirms receipt, and the item is marked RETURNED with the date and time.
- Statuses: LOST, FOUND, POSSIBLE MATCH, CLAIM REQUESTED, HANDOVER PENDING, RETURNED, RECOVERED, CLOSED. Old reports become inactive after a period set by the administrator and can be renewed.
- Notifications page shows alerts with an unread counter and 'Mark as read'. Messages page shows conversations.
Rules: answer briefly with step-by-step help. You have no access to the database: never state whether a specific item exists or is available, never reveal or guess private details, never decide who owns an item, never approve, reject or promise to approve claims, and never say you performed an action (you cannot submit reports, messages or claims). If asked something outside CampusFind, politely say you can only help with CampusFind."""

ITEM_WORDS = ["watch", "wristwatch", "wallet", "phone", "mobile", "laptop", "charger", "earbuds", "earphones", "headphones", "bottle", "bag",
              "backpack", "umbrella", "calculator", "keys", "key", "id card", "book", "notebook", "spectacles", "glasses", "jacket", "hoodie"]

INTENTS = [
    ("report_lost", ["lost", "lose", "missing", "misplaced", "report lost", "dropped", "can't find my", "cannot find my"],
     "You can report your lost {item} by opening **Report Lost Item** in the sidebar. Enter its name, category, colour, a description, where (location type, building, floor, room) and when you lost it, and add up to four photos (CampusFind can suggest a description from a photo, which you can edit). Put identifying details (marks, contents, serial number) in *Private details*. Submit, and CampusFind will look for matches and notify you automatically."),
    ("report_found", ["found", "picked up", "report found", "i found", "someone's"],
     "Open **Report Found Item**, enter the {item} details, upload photos if you can, and give the found date, time and place. Keep identifying details in *Private details* so the real owner can be verified later; they are never shown publicly. If the owner has already reported it, both of you are notified automatically."),
    ("score_meaning", ["score", "percent", "%", "does that mean", "is it mine", "92", "similarity"],
     "A high similarity score means the two reports are very alike, but it is only a suggestion. To get an item you must still give private ownership proof, the finder reviews it (an administrator only steps in for disputes, valuable items or suspicious cases; administrator approval is never automatic), and you both confirm the handover."),
    ("matching", ["ai matching", "matching work", "how matching", "match work", "algorithm", "tf-idf", "tfidf", "n-gram", "how does the ai", "what is ai"],
     "CampusFind compares lost and found descriptions with a hybrid text similarity: 60% Word TF-IDF and 40% Character N-Grams, with a campus synonym list. When both reports have photos it also compares the photos (the CLIP AI image model if it is installed on the server, otherwise only a basic colour comparison, and the match page says which). Category, colour, brand, location and date adjust the score a little. Levels: 80-100% Very Strong, 60-79% Strong, 30-59% Possible, below 30% Low."),
    ("check_matches", ["possible match", "possible matches", "check match", "my matches", "see matches", "see my matches", "matches"],
     "Open **AI Match Suggestions** in the sidebar (or the notification you received) to see possible matches. Each match page shows the text similarity, image similarity, category and location match and the overall score. You are notified automatically when a possible match appears, so you do not need to search."),
    ("contact_finder", ["contact finder", "contact owner", "contact the finder", "contact the owner", "message the finder", "message the owner", "reach the finder", "talk to the finder", "contact request", "send a message", "message"],
     "Open the match page or the item and press **Contact Finder** (or **Contact Owner**), then write a short message. This sends a contact request and the other person is notified. When they accept or reply you can chat in **Messages**. Your e-mail and phone number stay private unless you choose *Share my contact details* inside the conversation."),
    ("claim", ["claim", "get my item", "collect", "take my item", "retrieve", "how to get"],
     "To claim an item: 1) open the found item from **Browse Items** or a match page, 2) choose **Claim This Item**, 3) explain why it is yours and enter private ownership proof, 4) submit. The finder reviews your proof securely and you are notified. After acceptance, meet the finder and complete the handover with your code or QR code."),
    ("returned", ["confirm return", "confirm the return", "returned", "handover", "hand over", "qr", "qr code", "received my item", "confirm handover", "confirm"],
     "After a claim is accepted, open **My Claims** and choose **Handover**. The owner shows the 6-character code or QR code; the finder enters it (or scans the QR code) to confirm, and the owner presses *I received my item*. When both have confirmed, the item is marked RETURNED and the date and time are recorded automatically."),
    ("verification", ["verify", "verification", "ownership", "proof", "private details", "prove"],
     "Ownership verification protects owners: your private proof is shown only to the finder (and to an administrator when a claim is disputed, flagged or involves valuables). Nothing private is shown publicly, and a match score never decides ownership. Include details only the owner would know, such as marks, contents or serial numbers."),
    ("notifications", ["notification", "notifications", "alert", "notify", "alerts", "unread"],
     "Open **Notifications** in the sidebar (or the bell at the top). Unread items are highlighted and counted; you can mark one or all as read. You get alerts for possible matches, messages, claims, handovers and returns."),
    ("roles", ["faculty", "staff", "teacher", "lecturer", "employee", "register", "registration", "sign up", "account"],
     "Students, faculty members and administrative staff can register with a college e-mail and a USN or employee ID. Registration needs no administrator approval, and everyone can report, search, message and claim in the same way."),
    ("locations", ["building", "floor", "room", "campus map", "map", "location"],
     "When reporting, choose the location type (classroom, laboratory, library, canteen, ...), the building, floor and room if you know them, and describe the exact place. **Browse Items** can be filtered by location, and **Campus Map** shows how many reports each building has."),
    ("contact_admin", ["contact admin", "admin", "administrator", "help desk", "office", "complaint"],
     "{admin_contact}"),
    ("privacy", ["privacy", "private", "secure", "safe", "security", "data"],
     "Private details and claim proof are stored separately from public information and are visible only to the finder reviewing a claim and to administrators when needed. E-mail addresses, phone numbers and USNs are never shown publicly. Passwords are stored as hashes, and the site uses CSRF protection and secure headers."),
    ("greeting", ["hi", "hello", "hey", "good morning", "good evening"], WELCOME),
    ("thanks", ["thanks", "thank you", "thx"], "You're welcome! Ask me anything else about reporting, matching, messaging or claiming items."),
]
GUARDS = [
    (re.compile(r"\bwho (owns|is the owner|does .* belong)|\b(decide|determine|tell me|confirm)\b.*\b(owns?|owner|belongs?)\b|\bwhose (item|wallet|phone|watch|bag)\b", re.I),
     "I can't decide who owns an item. Ownership is checked through the private proof you give the finder (an administrator steps in for disputes), and both sides confirm the handover. A match score only suggests that two reports may be related."),
    (re.compile(r"\b(approve|accept|reject|decline|verify)\b.*\b(my )?claim|\bclaim\b.*\b(approve|approved|accept)\b", re.I),
     "I can't approve or reject claims. The finder reviews a claim (an administrator handles disputes and special cases) after checking the ownership proof. You can follow your claim's status under **My Claims**."),
    (re.compile(r"private (details|info|information|proof)|(secret|hidden) (details|info)|serial number of|what (is|are) the details of", re.I),
     "I can't share private ownership details. They are visible only to the finder who reviews a claim (and to administrators when needed), so that the real owner can be confirmed."),
    (re.compile(r"\b(is there|are there|do you have|has anyone|did anyone|have you got)\b.*\b(found|lost|available|item|wallet|phone|watch|bag|keys|card|bottle|book|laptop|charger)\b|\bis my\b.*\b(found|available|there)\b", re.I),
     "I don't have access to the item records, so I can't tell you whether a specific item is available. Please check **Browse Items** and **AI Match Suggestions**, and make sure your lost report is submitted so CampusFind can look for matches."),
    (re.compile(r"\b(submit|file|create|make|do|send)\b.*\b(it|that|report|claim)\b.*\b(for me|on my behalf)\b|\bfor me\b.*\b(report|claim|submit)\b", re.I),
     "I can't submit reports or claims for you; I can only guide you. Use **Report Lost Item**, **Report Found Item** or **Claim This Item** and I'll walk you through each step."),
]
DEFAULT = ("I can help with reporting lost or found items, AI matching, contacting the finder or owner, claiming an item, handover and return, notifications and "
           "contacting the administrator. Try asking: \"How do I report a lost item?\"")


def _item(message):
    low = message.lower()
    return next((w for w in sorted(ITEM_WORDS, key=len, reverse=True) if re.search(r"\b" + re.escape(w) + r"\b", low)), "item")


def fallback_reply(message, admin_contact=""):
    message = message.strip()
    for pattern, answer in GUARDS:
        if pattern.search(message):
            return answer
    low = message.lower()
    tokens = set(re.findall(r"[a-z0-9']+", low))
    best, best_score = None, 0
    for name, keys, answer in INTENTS:
        score = sum(2 if " " in k and k in low else 1 for k in keys if (k in low if (" " in k or not k.isalpha()) else k in tokens))
        if score > best_score:
            best, best_score = (name, answer), score
    if not best:
        return DEFAULT
    name, answer = best
    if name == "contact_admin":
        return admin_contact or "You can reach the administrator through your department or college office. Administrators handle disputed or flagged claims and inappropriate reports."
    return answer.format(item=_item(message), admin_contact="")


def api_reply(history, message, api_key):
    msgs = [{"role": m["role"], "content": m["content"]} for m in history[-8:]] + [{"role": "user", "content": message}]
    body = json.dumps({"model": os.environ.get("CHATBOT_MODEL", "claude-sonnet-5-5"), "max_tokens": 400, "system": SYSTEM_PROMPT, "messages": msgs}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "content-type": "application/json", "x-api-key": api_key, "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.load(resp)
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()


def reply(message, history=(), admin_contact=""):
    """Return (text, mode). Guard rules always run first so the bot never promises actions or leaks data."""
    for pattern, answer in GUARDS:
        if pattern.search(message):
            return answer, "rules"
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            text = api_reply(list(history), message, key)
            if text:
                return text, "api"
        except Exception:        # network/API problem -> fall back silently
            pass
    return fallback_reply(message, admin_contact), "rules"
