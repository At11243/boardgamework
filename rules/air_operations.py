"""Airbase launch allowance and active-face wing sizes (R16a 4.B.3, 5.B.1)."""
from fractions import Fraction
from rules.foundations import to_fraction
from rules.sides import nationality_key


AIR_READINESS_PHASE = "initial_air_and_naval_coop"
AIR_TRANSFER_PHASE = "movement_ground_and_air"
WING_SIZES = {"Wing": Fraction(1), "Squadron": Fraction(1, 2)}
AIRBASE_SUPPLY_REDUCTIONS = {"in_supply": 0, "continental_overextended": 0,
                             "overseas_overextended": 1, "out_and_isolated": 2, "airstrip": 0}
AIRPORT_CAPACITY = {"Great City": 6, "Major City": 6, "Small City": 3, "Large Town": 1}


def dedicated_interceptor(ratings):
    """Code I restricts missions to Interception and Transfer under R16a 5.B.4.h."""
    code = (ratings.get("capacity_code") or "").strip().upper()
    return code not in ("N/A", "UNKNOWN") and "I" in code


def unbracketed_code_t(code):
    """R16a 5.B.4.q. A bracketed (T) is eligible for BAI."""
    return "T" in (code or "").upper().replace(" ", "").replace("(T)", "")


def basing_facilities(state):
    strip = int(bool(state.get("strip")))
    fields = state.get("field_capacity", 0)
    return {name for name, capacity in (("airstrip", strip), ("airfield", fields),
                                        ("permanent", state["capacity"] - strip - fields)) if capacity > 0}


# R16a 3.A.8.d.iii.3, printed p15 / PDF p17. Use a site review for unclassified areas.
MUD_DEVELOPED = frozenset(("germany", "austria", "czechoslovakia", "bohemia and moravia", "denmark", "norway",
                           "sweden", "netherlands", "belgium", "france", "luxembourg", "united kingdom",
                           "switzerland", "ireland"))
MUD_OUTSIDE = frozenset(("finland", "soviet union", "ussr", "poland", "hungary", "romania", "bulgaria",
                         "croatia", "yugoslavia", "serbia", "greece", "albania", "turkey", "iran", "iraq", "syria",
                         "estonia", "latvia", "lithuania", "spain", "portugal"))


def muddy_runway_capacity(capacity, city, fields, strip):
    """Capacity lost by facility category on a site subject to mud closure."""
    airport = capacity - sum(fields) - int(strip)
    closed = {}
    if airport and city not in ("Major City", "Great City"):
        closed["permanent"] = airport
    if small_fields := sum(size for size in fields if size < 6):
        closed["airfield"] = small_fields
    return closed


def airbase_loss_disposition(row, uid):
    return row.get("aircraft_dispositions", {}).get(uid, row.get("loss_disposition", "EFT"))


def remove_airbase_capacity(state, *, field_capacity=0, strip=False):
    amount = 1 if strip else field_capacity
    if (type(amount) is not int or not 0 < amount <= state["capacity"]
            or strip and not state.get("strip") or not strip and amount != state.get("field_capacity")):
        raise ValueError("Only reviewed airfield or airstrip capacity can be removed.")
    capacity = state["capacity"] - amount
    after = {**state, "capacity": capacity, "hits": min(state["hits"], capacity + 1) if capacity else 0}
    if strip:
        after.pop("strip", None)
        after.pop("strip_station", None)
    else:
        after.pop("field_capacity", None)
        after.pop("constructed_fields", None)
        after.pop("mud_field_sizes", None)
        after.pop("restricted_capacity", None)
    if not capacity:
        after["removed"] = True
        after.pop("engineering_repairs", None)
    return after


def airbase_escape_modifier(nation, year):
    nation = nationality_key(nation)
    if nation in ("soviet union", "soviet", "ussr"):
        return -2 if year <= 1940 else -1 if year == 1941 else 0 if year == 1942 else 1
    if nation in ("united kingdom", "britain", "great britain", "british commonwealth", "canada", "australia",
                  "new zealand", "south africa", "british india", "india"):
        return 1 if year <= 1941 else None
    return {"germany": 2, "finland": 1, "italy": 1}.get(nation)


def aircraft_wing_size(definition, face):
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Air unit"
            or face not in ("front", "back")):
        return None
    face_definition = definition.get("faces", {}).get(face, {})
    return WING_SIZES.get(face_definition.get("unit_size_override") or definition.get("unit_size"))


def operational_air_capacity(capacity, hits, supply_status=None, *, water_only=False):
    if supply_status is not None and (not isinstance(supply_status, str) or supply_status not in AIRBASE_SUPPLY_REDUCTIONS):
        raise ValueError("Choose a valid airbase supply condition.")
    if type(water_only) is not bool or type(capacity) is not int or type(hits) is not int:
        raise ValueError("Record whole airbase capacity and damage.")
    if water_only:
        if capacity or hits:
            raise ValueError("A port-only floatplane base has no runway capacity or runway hits.")
        return 0
    if capacity < 1 or not 0 <= hits <= capacity + 1:
        raise ValueError("Enter a positive printed capacity and damage between zero and capacity plus one.")
    return max(0, capacity - hits - AIRBASE_SUPPLY_REDUCTIONS.get(supply_status, 0))


def air_supply_allows_mission(status, mission):
    return status not in ("E2", "U2", "U3") or mission == "transfer"


def supplied_bombing_factor(printed, status):
    return to_fraction(printed) / (2 if status in ("E1", "U1") else 1)


def u3_atac_modifier(firing_acev=None, opposing_acev=None):
    """Correction to an ATAC DRM that already includes the national ACEVs."""
    return (max(0, opposing_acev or 0) - max(0, firing_acev or 0)
            - (2 if firing_acev is not None else 0))


def basic_transfer_range(definition, face):
    if aircraft_wing_size(definition, face) is None:
        raise ValueError("Transfer requires a verified aircraft with a reviewed Wing or Squadron face.")
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    if not kind or kind in ("N/A", "UNKNOWN"):
        raise ValueError("Review the aircraft type on its active face.")
    if kind == "G":
        raise ValueError("A glider must transfer with a Type T tug (R16a 8.D).")
    return printed_air_range(aircraft) * 6


def printed_air_range(aircraft):
    try:
        printed = to_fraction(aircraft.get("range"))
    except ValueError as error:
        raise ValueError("Review the positive printed range of the current aircraft face.") from error
    if printed <= 0:
        raise ValueError("Review the positive printed range of the current aircraft face.")
    return printed
