"""Smart matching: TF-IDF + cosine similarity over item text.

The matcher only RANKS candidates. Ownership is always confirmed by a human
(claim proof + admin review), as stated in the Review 1 design.
"""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def item_text(item):
    """Title is repeated so it carries more weight than the free-text description."""
    return f"{item['title']} {item['title']} {item['description']} {item['location']}"


def rank_matches(target, candidates, min_score=0.1, top_n=5):
    """Return [(candidate, score)] sorted best-first, keeping scores >= min_score."""
    candidates = list(candidates)
    if not candidates:
        return []
    texts = [item_text(target)] + [item_text(c) for c in candidates]
    try:
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform(texts)
    except ValueError:  # empty vocabulary (e.g. only stop-words)
        return []
    scores = cosine_similarity(matrix[0], matrix[1:]).ravel()
    ranked = sorted(zip(candidates, scores), key=lambda pair: -pair[1])
    return [(c, float(s)) for c, s in ranked if s >= min_score][:top_n]
