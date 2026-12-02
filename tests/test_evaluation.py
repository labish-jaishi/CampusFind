import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evaluation"))
from evaluate import BASELINE, FINAL, evaluate  # noqa: E402


def test_matcher_beats_chance_on_sample_pairs():
    r = evaluate("sample_pairs.json", **FINAL)
    assert r["top3"] >= 0.8 and r["top1"] >= 0.6     # chance: top-3 30%, top-1 10%


def test_final_matcher_not_worse_than_baseline_on_hard_pairs():
    base, final = evaluate("hard_pairs.json", **BASELINE), evaluate("hard_pairs.json", **FINAL)
    assert final["top1"] >= base["top1"] and final["top3"] >= base["top3"]
    assert final["top3"] >= 0.9                       # chance with 20 candidates: 15%
