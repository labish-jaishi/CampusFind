import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evaluation"))
from evaluate import evaluate  # noqa: E402


def test_matcher_beats_chance_on_labeled_pairs():
    r = evaluate()
    assert r["top3"] >= 0.8      # chance for top-3 among 10 candidates is 30%
    assert r["top1"] >= 0.6      # chance for top-1 is 10%
