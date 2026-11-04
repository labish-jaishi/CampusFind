from matcher import rank_matches


def item(title, desc, loc):
    return {"title": title, "description": desc, "location": loc}


def test_true_match_ranks_first():
    lost = item("Black leather wallet", "Small black leather wallet lost near the library.", "Library")
    good = item("Black wallet", "Black leather wallet found by library entrance.", "Library entrance")
    other = item("Red umbrella", "Red folding umbrella in seminar hall.", "Seminar hall")
    ranked = rank_matches(lost, [other, good])
    assert ranked[0][0] is good
    assert ranked[0][1] > 0.3


def test_unrelated_items_below_threshold():
    lost = item("Black leather wallet", "Wallet lost near the library.", "Library")
    other = item("Red umbrella", "Red folding umbrella in seminar hall.", "Seminar hall")
    assert rank_matches(lost, [other]) == []


def test_empty_candidates_and_empty_vocabulary():
    assert rank_matches(item("a", "the", "of"), []) == []
    assert rank_matches(item("the", "and", "of"), [item("the", "and", "of")]) == []


def test_top_n_limits_results():
    lost = item("Blue bottle", "Blue steel bottle", "Canteen")
    cands = [item("Blue bottle", f"Blue steel bottle {i}", "Canteen") for i in range(8)]
    assert len(rank_matches(lost, cands, top_n=3)) == 3
