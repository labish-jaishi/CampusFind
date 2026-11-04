"""Measure matcher quality on labeled lost/found pairs (no category filter = harder test).

Each lost report is ranked against ALL found reports; we check where its true partner lands.
Run:  python evaluation/evaluate.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from matcher import rank_matches  # noqa: E402


def to_item(t):
    return {"title": t[0], "description": t[1], "location": t[2]}


def evaluate(path=None, min_score=0.0):
    path = path or os.path.join(os.path.dirname(__file__), "sample_pairs.json")
    pairs = json.load(open(path))
    founds = [to_item(p["found"]) for p in pairs]
    top1 = top3 = 0
    for i, p in enumerate(pairs):
        ranked = rank_matches(to_item(p["lost"]), founds, min_score=min_score, top_n=len(founds))
        order = [founds.index(c) for c, _ in ranked]
        top1 += order[:1] == [i]
        top3 += i in order[:3]
    n = len(pairs)
    return {"pairs": n, "top1": top1 / n, "top3": top3 / n}


if __name__ == "__main__":
    r = evaluate()
    print(f"Labeled pairs: {r['pairs']}")
    print(f"Top-1 accuracy: {r['top1']:.0%}")
    print(f"Top-3 accuracy: {r['top3']:.0%}")
