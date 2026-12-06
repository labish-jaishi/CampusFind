"""Smart matching: hybrid TF-IDF similarity over item text.

score = 0.6 * word-level TF-IDF cosine  +  0.4 * character-n-gram TF-IDF cosine
- word level catches shared vocabulary (bigrams, stop-words removed)
- character n-grams tolerate spelling variants and typos ("calculater")
- a small campus synonym list lets "glasses" match "spectacles", "flask" match "bottle", etc.
The matcher only RANKS candidates. Ownership is confirmed by claim proof + admin review.
"""
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

SYNONYMS = {
    "flask": "bottle", "tumbler": "bottle", "sipper": "bottle",
    "glasses": "spectacles", "eyeglasses": "spectacles", "specs": "spectacles",
    "earphones": "earbuds", "headphones": "earbuds", "headset": "earbuds", "airpods": "earbuds", "buds": "earbuds",
    "bag": "backpack", "rucksack": "backpack", "schoolbag": "backpack",
    "adapter": "charger", "adaptor": "charger",
    "purse": "wallet", "billfold": "wallet",
    "cellphone": "phone", "mobile": "phone", "smartphone": "phone",
    "keychain": "key", "usb": "pendrive", "thumbdrive": "pendrive",
    "hoodie": "jacket", "sweatshirt": "jacket", "grey": "gray", "steel": "metal",
    "wristwatch": "watch", "smartwatch": "watch", "timepiece": "watch", "cafeteria": "canteen", "mess": "canteen", "calc": "calculator",
}
PHRASES = [(r"\b(id|identity|i) ?-?card\b", "idcard"), (r"\bpen ?drive\b|\bflash drive\b", "pendrive")]


def normalize(text):
    text = text.lower()
    for pattern, repl in PHRASES:
        text = re.sub(pattern, repl, text)
    words = []
    for w in re.findall(r"[a-z0-9]+", text):
        w = SYNONYMS.get(w, w)
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]                       # crude plural stripping: keys -> key
        words.append(w)
    return " ".join(words)


def item_text(item):
    """Title is repeated so it carries more weight than the free-text description."""
    return f"{item['title']} {item['title']} {item['description']} {item['location']}"


def rank_matches(target, candidates, min_score=0.1, top_n=5, hybrid=True, synonyms=True):
    """Return [(candidate, score)] sorted best-first, keeping scores >= min_score."""
    candidates = list(candidates)
    if not candidates:
        return []
    texts = [item_text(target)] + [item_text(c) for c in candidates]
    if synonyms:
        texts = [normalize(t) for t in texts]
    try:
        word = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform(texts)
    except ValueError:  # empty vocabulary (e.g. only stop-words)
        return []
    scores = cosine_similarity(word[0], word[1:]).ravel()
    if hybrid:
        chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform(texts)
        scores = 0.6 * scores + 0.4 * cosine_similarity(chars[0], chars[1:]).ravel()
    ranked = sorted(zip(candidates, scores), key=lambda pair: -pair[1])
    return [(c, float(s)) for c, s in ranked if s >= min_score][:top_n]


def text_similarity(a, b):
    """Advisory similarity (0-1) between two free-text strings, using the same hybrid score."""
    if not a or not b:
        return 0.0
    ranked = rank_matches({"title": "", "description": a, "location": ""},
                          [{"title": "", "description": b, "location": ""}], min_score=0.0)
    return ranked[0][1] if ranked else 0.0


def match_level(score):
    """(label, css class) for a similarity score, using the project's four levels."""
    if score >= 0.80:
        return "Very Strong Match", "ok"
    if score >= 0.60:
        return "Strong Match", "ok"
    if score >= 0.30:
        return "Possible Match", "pending"
    return "Low Similarity", "muted"
