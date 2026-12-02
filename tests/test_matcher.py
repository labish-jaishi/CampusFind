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


def test_synonyms_match_different_wording():
    lost = item("Spectacles", "Silver frame glasses in a blue case.", "Auditorium")
    good = item("Eyeglasses", "Silver frame specs with a blue case.", "Auditorium")
    other = item("Black umbrella", "Black umbrella with wooden handle.", "Block A")
    assert rank_matches(lost, [other, good])[0][0] is good


def test_typo_tolerance_from_character_ngrams():
    lost = item("Casio calculator", "Scientific calculator lost in lab.", "Lab")
    typo = item("Casio calculater", "Scientific calculater found in the lab.", "Lab")
    other = item("Red umbrella", "Red folding umbrella.", "Seminar hall")
    assert rank_matches(lost, [other, typo])[0][0] is typo


def test_normalize_handles_plurals_and_phrases():
    from matcher import normalize
    assert normalize("Student ID-card and keys") == "student idcard and key"
