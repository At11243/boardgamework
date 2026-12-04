"""Campaign ownership changes under R16a 2.G.3–5 and 7.H.2.a–b."""

SIDES = ("axis", "allied", "neutral")

# Active-face combat types under R16a 7.H.2.a. Staff, construction, rail,
# logistics and artillery support do not contribute occupation SP.
REGULAR_COMBAT_TYPES = frozenset({
    "Infantry", "Light Infantry", "Mountain Infantry", "Motorized Infantry", "Airborne",
    "Armour", "Light Armour", "Heavy Armour", "Mechanised", "Cavalry", "Penal",
    "Cavalry/Mechanised", "Motorcycle", "Bicycle Infantry", "Naval Infantry",
    "Air Landing", "Glider", "Commando/Special Forces", "Combat Engineer", "Assault Engineer",
    "Flamethrower Tanks", "Assault Gun", "Tank Destroyer", "Engineer Tanks", "Machine Gun",
    "Political Police", "Security", "Border", "Anti Tank", "Light Antiaircraft", "Fortress", "Static",
    "Reserve", "Training",
})


def occupation_status(owner, points_by_side):
    """Return a temporary controller or a qualifying claimant for known land."""
    if owner not in ("axis", "allied") or len(points_by_side) != 1:
        return None, None
    side, points = next(iter(points_by_side.items()))
    if side == owner:
        return None, None
    if points >= 1:
        return None, side
    # 2.G.4 and 7.H.2.a describe sub-1-SP occupation generally. 7.H.2.b
    # explicitly describes the half-SP case and when temporary control ends.
    return (side, None) if points > 0 else (None, None)
