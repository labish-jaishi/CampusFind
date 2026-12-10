"""Display names: faculty often register as "Dr. Priya Menon", so the 'first name' must skip titles."""
TITLES = {"dr", "dr.", "prof", "prof.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "mx", "mx.", "er", "er.", "sri", "smt", "smt."}


def first_name(name):
    parts = (name or "").split()
    for i, p in enumerate(parts):
        if p.lower() not in TITLES:
            return p if i == 0 else f"{parts[0]} {p}"      # keep the title: "Dr. Priya"
    return name or ""
