"""Campus locations (edit these lists to match your institution) and the helpers that describe a place."""
LOCATION_TYPES = ["Classroom", "Laboratory", "Library", "Canteen", "Playground", "Parking Area", "Hostel", "Auditorium", "Washroom", "Other"]
BUILDINGS = ["Main Block", "Block A", "Block B", "Block C", "Library Building", "Canteen Block", "Hostel Block", "Auditorium", "Sports Ground", "Parking Area", "Outdoors / Other"]
FLOORS = ["Ground", "1", "2", "3", "4", "5 or above"]
COLORS = ["Black", "White", "Grey", "Silver", "Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Pink", "Brown", "Beige", "Gold", "Multicolour"]
COLOR_FAMILY = {"grey": "grey", "silver": "grey", "brown": "brown", "beige": "brown", "gold": "brown"}   # near colours count as a match

# Schematic campus map (not a survey): x, y, width, height inside a 760 x 420 canvas. Move the boxes to resemble your campus.
MAP_LAYOUT = {
    "Main Block": (270, 40, 220, 90), "Block A": (60, 40, 170, 90), "Block B": (530, 40, 170, 90), "Block C": (60, 170, 170, 80),
    "Library Building": (270, 170, 220, 80), "Canteen Block": (530, 170, 170, 80), "Auditorium": (60, 290, 170, 80),
    "Hostel Block": (270, 290, 100, 80), "Sports Ground": (390, 290, 100, 80), "Parking Area": (530, 290, 170, 80),
}


def location_text(item):
    """One readable line for any report, old or new: 'Library entrance · Library Building · Floor 2 · Room 204'."""
    def val(key):
        try:
            return (item[key] or "").strip()
        except (KeyError, IndexError):
            return ""
    parts = [val("location")]
    if val("building") and val("building").lower() not in val("location").lower():
        parts.append(val("building"))
    if val("floor"):
        parts.append("Floor " + val("floor") if val("floor").lower() != "ground" else "Ground floor")
    if val("room"):
        parts.append("Room " + val("room"))
    return " · ".join(p for p in parts if p) or "—"
