"""Smart item status. The stored `status` column stays open / claimed / returned (so old data and queries keep working);
the eight statuses shown to users are derived from it plus a few facts about the report."""

STATE_CSS = {"LOST": "lost", "FOUND": "found", "POSSIBLE MATCH": "pending", "CLAIM REQUESTED": "pending", "HANDOVER PENDING": "pending",
             "RETURNED": "returned", "RECOVERED": "returned", "CLOSED": "muted"}
GROUPS = {"POSSIBLE MATCH": "matched", "CLAIM REQUESTED": "matched", "HANDOVER PENDING": "matched", "RETURNED": "returned", "RECOVERED": "returned"}


def state_cols(kind, alias="i", threshold=0.30):
    """SQL fragment adding has_claim and has_match to a SELECT over the lost/found table (threshold comes from settings, cast to float)."""
    col = "found_id" if kind == "found" else "lost_id"
    return (f"EXISTS(SELECT 1 FROM claims c WHERE c.{col} = {alias}.id AND c.status = 'pending') AS has_claim, "
            f"EXISTS(SELECT 1 FROM matches m WHERE m.{col} = {alias}.id AND m.review != 'dismissed' AND m.score >= {float(threshold)}) AS has_match")


def _get(row, key, default=None):
    try:
        value = row[key]
    except (KeyError, IndexError):
        return default
    return default if value is None else value


def display_status(kind, row):
    """LOST / FOUND / POSSIBLE MATCH / CLAIM REQUESTED / HANDOVER PENDING / RETURNED / RECOVERED / CLOSED."""
    status = _get(row, "status", "open")
    if status == "returned":
        return "RECOVERED" if _get(row, "outcome") == "recovered" else "RETURNED"
    if not _get(row, "is_active", 1) or _get(row, "hidden", 0):
        return "CLOSED"
    if status == "claimed":
        return "HANDOVER PENDING"
    if _get(row, "has_claim", 0):
        return "CLAIM REQUESTED"
    if _get(row, "has_match", 0):
        return "POSSIBLE MATCH"
    return "LOST" if kind == "lost" else "FOUND"


def annotate(kind, rows):
    """Rows -> dicts that also carry `state`, `state_css` and `groups` (used by the dashboard tabs)."""
    out = []
    for r in rows:
        d = dict(r)
        d["kind"] = kind
        d["state"] = display_status(kind, d)
        d["state_css"] = STATE_CSS[d["state"]]
        d["groups"] = " ".join(x for x in (kind, GROUPS.get(d["state"])) if x)
        out.append(d)
    return out
