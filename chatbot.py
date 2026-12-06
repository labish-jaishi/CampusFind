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

WELCOME = ("Hello! Welcome to CampusFind AI Assistant. I can help you report lost items, search for found belongings, "
           "understand matching results and guide you through the claiming process.")
SUGGESTIONS = ["How do I report a lost item?", "I found a wallet. How can I report it?", "What is AI matching?",
               "How do I claim an item?", "How does ownership verification work?", "How do I contact the admin?"]

SYSTEM_PROMPT = """You are CampusFind AI Assistant, a helpful guide for students using CampusFind, a campus lost-and-found website.
Facts about the system:
- Students register, then use 'Report Lost Item' or 'Report Found Item' (name, category, description, optional image, date, location, and private details).
- Private details are never shown publicly; they are used only to verify ownership.
- Matching compares lost and found descriptions with a hybrid score: 60% word TF-IDF + 40% character n-grams, after a campus synonym list, plural normalisation, category and date filters.
- Match levels: 80-100% Very Strong, 60-79% Strong, 30-59% Possible, below 30% Low Similarity. Alerts are sent for 30% and above.
- A similarity score is only a suggestion. To claim an item the student submits an explanation and private ownership proof; an administrator must approve it. Claim statuses: Pending, Approved, Rejected, Returned.
- Notifications appear in the Notifications page. Administrators manage claims and returns.
Rules: answer briefly with step-by-step help. You have no access to the database: never state whether a specific item exists or is available, never reveal or guess private details, never approve, reject or promise to approve claims, and never say you performed an action (you cannot submit reports or claims). If asked something outside CampusFind, politely say you can only help with CampusFind."""

ITEM_WORDS = ["watch", "wristwatch", "wallet", "phone", "mobile", "laptop", "charger", "earbuds", "earphones", "headphones", "bottle", "bag",
              "backpack", "umbrella", "calculator", "keys", "key", "id card", "book", "notebook", "spectacles", "glasses", "jacket", "hoodie"]

INTENTS = [
    ("report_lost", ["lost", "lose", "missing", "misplaced", "report lost", "dropped", "can't find my", "cannot find my"],
     "You can report your lost {item} by opening **Report Lost Item** in the sidebar. Enter its name, category, description, date and location, add an image if you have one, and put identifying details (marks, contents, serial number) in *Private details*. Then submit. CampusFind will look for potential matches and notify you."),
    ("report_found", ["found", "picked up", "report found", "i found", "someone's"],
     "Open **Report Found Item**, enter the {item} details, upload an image if you can, and provide the found date and location. Keep identifying details in *Private details* so the real owner can be verified later; they are never shown publicly. Please hand the item to the administrator or as instructed on campus."),
    ("score_meaning", ["score", "percent", "%", "does that mean", "is it mine", "92", "similarity"],
     "A high similarity score means the two descriptions are very alike, but it is only a suggestion. To get an item you must still submit ownership proof and receive administrator approval."),
    ("matching", ["ai matching", "matching work", "how matching", "match work", "algorithm", "tf-idf", "tfidf", "n-gram", "how does the ai", "what is ai"],
     "CampusFind compares lost and found descriptions with a hybrid similarity algorithm: 60% Word TF-IDF and 40% Character N-Grams. It also uses a campus synonym dictionary (for example glasses and spectacles), plural normalisation, and category and date filters. Levels: 80-100% Very Strong, 60-79% Strong, 30-59% Possible, below 30% Low Similarity."),
    ("claim", ["claim", "get my item", "collect", "take my item", "retrieve", "how to get"],
     "To claim an item: 1) open **Browse Items** or **AI Match Suggestions**, 2) open the found item and choose **Claim This Item**, 3) explain why it is yours and enter private ownership proof, 4) submit. The administrator reviews your claim; you will be notified when it is approved, rejected and when the item is returned."),
    ("verification", ["verify", "verification", "ownership", "proof", "private details", "prove"],
     "Ownership verification protects owners: the finder's private details and your private proof are compared by an administrator only. Nothing private is shown publicly, and claims are never approved automatically. Include details only the owner would know, such as marks, contents or serial numbers."),
    ("notifications", ["notification", "notifications", "alert", "notify", "alerts"],
     "Open **Notifications** in the sidebar to see alerts about potential matches, claims, approvals, rejections and returns. Unread items are highlighted; you can mark them all as read."),
    ("contact_admin", ["contact", "admin", "administrator", "help desk", "office", "complaint"],
     "{admin_contact}"),
    ("privacy", ["privacy", "private", "secure", "safe", "security", "data"],
     "Private details and claim proof are stored separately from public information and are visible only to the administrator who verifies the claim. Passwords are stored as hashes, and the site uses CSRF protection and secure headers."),
    ("greeting", ["hi", "hello", "hey", "good morning", "good evening"], WELCOME),
    ("thanks", ["thanks", "thank you", "thx"], "You're welcome! Ask me anything else about reporting, matching or claiming items."),
]
GUARDS = [
    (re.compile(r"\b(approve|accept|reject|decline|verify)\b.*\b(my )?claim|\bclaim\b.*\b(approve|approved|accept)\b", re.I),
     "I can't approve or reject claims. Only an administrator can do that after checking the ownership proof. You can follow your claim's status under **My Claims**."),
    (re.compile(r"private (details|info|information|proof)|(secret|hidden) (details|info)|serial number of|what (is|are) the details of", re.I),
     "I can't share private ownership details. They are visible only to the administrator who verifies a claim, so that the real owner can be confirmed."),
    (re.compile(r"\b(is there|are there|do you have|has anyone|did anyone|have you got)\b.*\b(found|lost|available|item|wallet|phone|watch|bag|keys|card|bottle|book|laptop|charger)\b|\bis my\b.*\b(found|available|there)\b", re.I),
     "I don't have access to the item records, so I can't tell you whether a specific item is available. Please check **Browse Items** and **AI Match Suggestions**, and make sure your lost report is submitted so CampusFind can look for matches."),
    (re.compile(r"\b(submit|file|create|make|do|send)\b.*\b(it|that|report|claim)\b.*\b(for me|on my behalf)\b|\bfor me\b.*\b(report|claim|submit)\b", re.I),
     "I can't submit reports or claims for you; I can only guide you. Use **Report Lost Item**, **Report Found Item** or **Claim This Item** and I'll walk you through each step."),
]
DEFAULT = ("I can help with reporting lost or found items, how AI matching works, claiming an item, ownership verification, notifications and "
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
        return admin_contact or "You can reach the administrator through your department or college office. The administrator also reviews every claim, so submitting a claim notifies them automatically."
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
