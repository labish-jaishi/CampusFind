"""Measure matcher quality on labeled lost/found pairs (no category filter = harder test).

Each lost report is ranked against ALL found reports; we check where its true partner lands.
Two datasets: sample_pairs.json (similar wording) and hard_pairs.json (different wording
+ look-alike distractors). We compare the baseline matcher with the final hybrid matcher.
Run:  python evaluation/evaluate.py
"""
import json
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
from matcher import rank_matches  # noqa: E402

BASELINE = dict(hybrid=False, synonyms=False)   # word TF-IDF only (the Review 2 matcher)
FINAL = dict(hybrid=True, synonyms=True)


def to_item(t):
    return {"title": t[0], "description": t[1], "location": t[2]}


def load(name):
    data = json.load(open(os.path.join(HERE, name)))
    if isinstance(data, list):
        data = {"pairs": data, "distractors": []}
    return data


def evaluate(name="sample_pairs.json", **kw):
    data = load(name)
    pairs = data["pairs"]
    founds = [to_item(p["found"]) for p in pairs] + [to_item(t) for t in data["distractors"]]
    top1 = top3 = 0
    for i, p in enumerate(pairs):
        ranked = rank_matches(to_item(p["lost"]), founds, min_score=0.0, top_n=len(founds), **kw)
        order = [founds.index(c) for c, _ in ranked]
        top1 += order[:1] == [i]
        top3 += i in order[:3]
    n = len(pairs)
    return {"lost": n, "pool": len(founds), "top1": top1 / n, "top3": top3 / n}


if __name__ == "__main__":
    print(f"{'Dataset':<18}{'Matcher':<10}{'Lost':>5}{'Pool':>6}{'Top-1':>8}{'Top-3':>8}")
    for name in ("sample_pairs.json", "hard_pairs.json"):
        for label, kw in (("baseline", BASELINE), ("final", FINAL)):
            r = evaluate(name, **kw)
            print(f"{name.split('_')[0]:<18}{label:<10}{r['lost']:>5}{r['pool']:>6}{r['top1']:>8.0%}{r['top3']:>8.0%}")
