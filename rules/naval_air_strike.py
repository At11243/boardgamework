"""Recorded Naval Unit Bombing under R16a 8.K.3–4.d and 8.L.2–3."""
from rules.dice import validate_roll
from rules.air_operations import air_supply_allows_mission, supplied_bombing_factor
from rules.carrier_air import deck_fuel, deck_mission_type, eligible_deck_aircraft, require_ready_deck
from rules.foundations import ceil_whole, floor_whole, to_fraction
from rules.air_weather import sea_bombing_points
from rules.movement_sequence import NAVAL_ORDER_WINDOWS, SIDES
from rules.naval_air_spotting import BANDS
from rules.naval_combat import HIT_POINTS, SEA_EFFECTS_DRM, critical_hits, naval_success, torpedo_damage
from rules.naval_service import transit_counter_result
from rules.naval_task_groups import escort_firing_rosters
from rules.supply import supply_marker_status

NAVAL_AIR_STRIKE = "naval_air_strike"


def naval_flights(row):
    return {row["aircraft"]["unit_id"]: row, **row.get("wingmen", {})}


def naval_deck_launches(row):
    launches = {}
    for flight in naval_flights(row).values():
        if deck := flight.get("carrier"):
            launches.setdefault(deck["ship"], deck)
    return launches.values()


def recorded_air_supply(unit, window):
    assessment = unit.get("ground_supply") or {}
    if assessment.get("player_turn") == window[:2]:
        return assessment["status"]
    marker = unit.get("supply_marker")
    return supply_marker_status(marker) if marker else None


def naval_attack_factors(base, grade, *, friendly_contact=False):
    amount = supplied_bombing_factor(base, grade)
    if amount < 0:
        raise ValueError("Review non-negative naval attack factors before applying supply.")
    return amount / (2 if friendly_contact else 1)


def require_automatic_naval_weapon(aircraft_type, code, *, torpedo=False):
    if set(code) & set("MOBP" if torpedo else "OBP"):
        raise ValueError("Use the reviewed workflow for specialist naval weapons.")
    if not torpedo and "M" in code and (aircraft_type.endswith("D") or "S" in code):
        raise ValueError("Review which bombing method applies to these combined missile and bombing abilities.")


def naval_bombing_points(printed, aircraft_type, band, distance, reach, grade, *, at_sea, friendly, code=""):
    """R16a 5.B.4.j, 8.B.6, 8.L.2–3 and 15.I.3. Preserve exact factors through defense."""
    require_automatic_naval_weapon(aircraft_type, code)
    if aircraft_type not in ("A", "B", "D", "HA", "HB", "NA", "NB", "ND", "NHB"):
        raise ValueError("Automatic bombing supports reviewed attack, dive and level bombers.")
    distance += 2 if at_sea else 0
    scale = {"normal": ("3/2" if distance * 4 <= reach else "1"), "extended": "1/2", "long": "1/4"}[band]
    value = naval_attack_factors(printed, grade, friendly_contact=friendly) * to_fraction(scale)
    return value * to_fraction("3/2") if aircraft_type.endswith("D") or "M" in code and not at_sea else value


def long_lance_air_critical(plan, plane):
    """R16a 8.L.3. A hit by Code S, M or T forces a critical on an eligible IJN hull."""
    reviewed = plan.get("ijn_long_lance", False)
    if type(reviewed) is not bool or reviewed and plan.get("target_code") not in ("CA", "CL", "DD"):
        raise ValueError("Review Long Lance eligibility on the contacted Japanese cruiser or destroyer.")
    return reviewed and bool(set(plane["code"]) & set("SMT"))


def rolled_naval_bombing(points, plan, plane, defense_target, roll):
    """One allocated ship, against which each committed bombing attempt is rolled."""
    require_automatic_naval_weapon(plane["type"], plane["code"])
    points = to_fraction(points)
    if (points < 0 or not isinstance(plan, dict) or type(plan.get("attack_drm")) is not int
            or type(plan.get("critical_drm")) is not int or type(plan.get("fraction_attempt")) is not bool
            or plan.get("sea") not in SEA_EFFECTS_DRM):
        raise ValueError("Review naval bombing factors, other DRMs and fractional conversion. Specialist weapons use review.")
    if "sea_support" in plan:
        if defense_target:
            raise ValueError("The at-sea bombing adjustment applies to targets at sea.")
        points = sea_bombing_points(points, plan["sea"], plan["sea_support"])
    attempts = floor_whole(points)
    if plan["fraction_attempt"] and points != attempts:
        attempts += 1
    dive = plane["type"].endswith("D")
    method = (3 if defense_target else 2) if dive else (
        0 if defense_target or set(plane["code"]) & set("VSM") else -2)
    modifier = plan["attack_drm"] + SEA_EFFECTS_DRM[plan["sea"]] + method + int("S" in plane["code"])
    if "M" in plane["code"]:
        modifier += 2
    long_lance = long_lance_air_critical(plan, plane)
    shots = []
    protection = plan.get("protection")
    if attempts and (type(protection) is not int or not 1 <= protection <= len(HIT_POINTS)):
        raise ValueError("Select a ship with reviewed protection in the located group.")
    for _ in range(attempts):
        die = roll("Naval bombing strike")
        result = naval_success(die["value"], modifier)
        critical = roll("Naval bombing critical") if result == "S" and (die["value"] == 10 or long_lance) else None
        extra_hits = critical_hits(critical["value"], plan["critical_drm"] + int(long_lance), protection) if critical else 0
        damage = int(result == "S") + extra_hits
        shots.append({"roll": die, "result": result, "critical": critical, "hits": damage})
    return {"attempts": attempts, "modifier": modifier, "shots": shots, "hits": sum(shot["hits"] for shot in shots)}


def aerial_torpedo_points(plane, wings, grade, *, friendly):
    kind, code, band = plane["type"][-1:], plane["code"], plane["band"]
    if kind not in "ABF" or not kind or "V" not in code:
        raise ValueError("Only eligible Type A, B or F torpedo aircraft can use the printed torpedo rates.")
    require_torpedo_band(kind, code, band)
    per_squadron = 3 if "C" in code else (2 if kind == "B" and band == "normal" else 1)
    return naval_attack_factors(2 * to_fraction(wings) * per_squadron, grade, friendly_contact=friendly)


def rolled_aerial_torpedoes(points, plan, plane, *, in_port, roll):
    if (plan.get("sea") not in SEA_EFFECTS_DRM or type(plan.get("attack_drm")) is not int
            or type(plan.get("critical_drm")) is not int or type(plan.get("fraction_attempt")) is not bool):
        raise ValueError("Review the naval torpedo DRMs and any fractional conversion.")
    points = to_fraction(points)
    if "sea_support" in plan:
        if in_port:
            raise ValueError("Stormy sea torpedo reductions apply to targets at sea.")
        points = sea_bombing_points(points, plan["sea"], plan["sea_support"], torpedo=True)
    attempts = floor_whole(points) + int(plan["fraction_attempt"] and points != floor_whole(points))
    modifier = plan["attack_drm"] + SEA_EFFECTS_DRM[plan["sea"]] + (3 if in_port else 0)
    if not attempts:
        return {"attempts": 0, "modifier": modifier, "hits": 0}
    protection, target = plan.get("protection"), plan.get("target_code")
    if type(protection) is not int or not 1 <= protection <= len(HIT_POINTS) or not isinstance(target, str):
        raise ValueError("Choose a torpedo target with reviewed ship type and protection.")
    long_lance = long_lance_air_critical(plan, plane)
    result = torpedo_damage({"attacks": attempts, "modifier": modifier, "critical_drm": plan["critical_drm"] + int(long_lance)},
                            protection, target, None, roll, force_criticals=in_port or long_lance, hull_multiplier=2 if in_port else 1)
    return {**result, "attempts": attempts, "modifier": modifier}


def validate_supply_bombing(review, grade, *, actual, friendly_contact, hits):
    if not air_supply_allows_mission(grade, "bombing"):
        raise ValueError("Aircraft at E2, U2 or U3 may only fly Transfer missions.")
    if review is None:
        if actual and grade in ("E1", "U1"):
            raise ValueError("Review the naval attack factors and chart attempts for this E1 or U1 aircraft.")
        return
    if not isinstance(review, dict) or review.get("grade") != grade:
        raise ValueError("Record the aircraft's current supply grade for naval bombing.")
    effective = naval_attack_factors(review.get("before_supply"), grade, friendly_contact=friendly_contact)
    attempts, successes = review.get("attempts"), review.get("successes")
    if (to_fraction(review.get("effective")) != effective or type(attempts) is not int or type(successes) is not int
            or not 0 <= successes <= attempts <= (ceil_whole(effective) if actual else 0)
            or hits and not successes):
        raise ValueError("Naval chart attempts and successful strikes must fit the modified attack factors.")


def require_attempt_slot(entries, uid, window, mover, kind):
    stamp = window[2], mover
    attempts = [entry["payload"] for entry in entries if entry["kind"] == NAVAL_AIR_STRIKE
                and entry["payload"]["window"][:2] == window[:2] and uid in naval_flights(entry["payload"])]
    if (len(attempts) >= (2 if kind in ("A", "D") else 1)
            or any((row["window"][2], row["mover"]) == stamp for row in attempts)):
        raise ValueError("Only Types A and D may make a second attempt, in a different naval movement segment.")
    return bool(attempts)


def located_group(die, target, friendly):
    if die >= 6:
        return target
    if die == 1:
        return friendly
    return None


def naval_contact_order(die):
    """Order opposing contact before misses and possible friendly contact."""
    return 0 if die >= 6 else 2 if die == 1 else 1


def require_torpedo_band(kind, code, band):
    # R16a 8.L.3.b: the listed Type B Code V aircraft can carry torpedoes beyond Normal.
    basic = kind[-1:]
    if band != "normal" and (basic in ("A", "F") or basic == "B" and {"C", "V"} <= set(code or "")):
        raise ValueError("This aircraft may carry torpedoes only at Normal naval range (R16a 8.L.3.b).")


def carrier_strike_loss_disposition(row):
    if (row.get("carrier") or row.get("shore_sortie")) and row.get("target_port") is False:
        return "EHT"
    return None


def validate_attack(row, changes):
    window, plane = row.get("window"), row.get("aircraft")
    if (not isinstance(window, list) or len(window) != 3 or window[2] not in NAVAL_ORDER_WINDOWS
            or row.get("side") not in SIDES or row.get("mover") not in SIDES or not isinstance(plane, dict)
            or not isinstance(row.get("target"), str) or not row["target"] or not isinstance(plane.get("unit_id"), str)
            or not isinstance(plane.get("type"), str) or not plane["type"]
            or row.get("method") not in ("Bombing", "Torpedo bombing")):
        raise ValueError("Record the naval segment, target and reviewed Naval Cooperation aircraft.")
    in_port = row.get("target_port")
    if type(in_port) is not bool:
        raise ValueError("Identify whether the target lies in port or at sea.")
    locate = validate_roll(row["locate"]) if row.get("locate") is not None else None
    if in_port == bool(locate) or locate and locate["roll_type"] != "1D10":
        raise ValueError("Locate a spotted group at sea with one D10. A spotted port target does not need a location roll.")
    friendly = row.get("friendly")
    actual = row["target"] if in_port else located_group(locate["value"], row["target"], friendly)
    before, after, hits = row.get("before_group"), row.get("after_group"), row.get("hits")
    ratings = row.get("ship_ratings")
    if (row.get("group_id") != actual or not isinstance(hits, dict) or not isinstance(ratings, dict)
            or hits.keys() != ratings.keys() or any(type(value) is not int or value < 1 for value in hits.values())
            or hits and not actual or (not actual and (before is not None or after is not None))):
        raise ValueError("Reviewed damage must belong to the group located by the recorded roll.")
    if not changes:
        raise ValueError("Record the aircraft snapshot.")
    air, *ships = changes
    validate_naval_flight(plane, air, row.get("carrier"), window, row["method"], in_port)
    if "bombing_supply" in row:
        validate_supply_bombing(row["bombing_supply"], recorded_air_supply(air["before"], window), actual=actual,
                                friendly_contact=bool(actual and actual == friendly), hits=hits)
    if actual:
        from rules.antiaircraft import expend_naval_aa, naval_aa_expenditure

        fire = (row.get("defense") or {}).get("aa_fire")
        source_ships = {source["id"]: source for source in fire["sources"] if source["class"] == "ship"} if fire else {}
        spent = naval_aa_expenditure(fire)
        if (not isinstance(before, dict) or not isinstance(after, dict)
                or not before.get("members") and not (row.get("naval_raid") and actual == row["target"])
                or not (hits.keys() | spent) <= set(before["members"]) or {change["unit_id"] for change in ships} != hits.keys() | spent
                or fire and (fire["port"] != row["target_port"] or set(source_ships) != set(before["members"])
                             or not row["target_port"] and len(source_ships) != len(fire["sources"]))):
            raise ValueError("Apply hits to the recorded manifest of the located group.")
        if fire and "escort_groups" in fire and fire["escort_groups"] != escort_firing_rosters(before):
            raise ValueError("Group AA must use the escorts in the contacted task group's saved roster.")
        sunk = set()
        for change in ships:
            ship = change["unit_id"]
            old = change["before"]
            if tuple(old["hex_key"]) != tuple(before["site"]) or ship in spent and old.get("naval_aa_spent", 0) != source_ships[ship]["spent"]:
                raise ValueError("Use the contacted ship's saved AA magazine.")
            firing = expend_naval_aa(old) if ship in spent else old
            profile = ratings.get(ship)
            if profile and (type(profile.get("protection")) is not int or not 1 <= profile["protection"] <= len(HIT_POINTS)
                            or not isinstance(profile.get("code"), str)):
                raise ValueError("Ship damage requires a reviewed hull rating.")
            if change["after"] != (transit_counter_result(firing, profile, hits[ship]) if profile else firing):
                raise ValueError("Ship damage must match the adjudicated hits and existing protection.")
            if change["after"] is None:
                sunk.add(ship)
        if after != {**before, "members": [ship for ship in before["members"] if ship not in sunk]}:
            raise ValueError("Keep surviving ships in the located group.")
    return {**row, "locate": locate, "counter_changes": changes}


def validate_naval_flight(plane, air, carrier, window, method, in_port, *, escort=False):
    distance, band = plane.get("distance"), plane.get("band")
    torpedo = method == "Torpedo bombing" and not escort
    if (to_fraction(plane.get("wings")) <= 0 or band not in BANDS or type(distance) is not int or distance < 0
            or distance + (0 if in_port else 2) > to_fraction(plane.get("range")) * to_fraction(BANDS[band][0])):
        raise ValueError("The recorded flight exceeds naval range.")
    if torpedo:
        require_torpedo_band(plane["type"], plane.get("code"), band)
    old, new = air["before"], air["after"]
    if carrier is not None:
        if not isinstance(carrier, dict):
            raise ValueError("Record the operating carrier and its mission origin.")
        cost = carrier.get("launch_cost", 1)
        if (not isinstance(carrier.get("before_group"), dict)
                or not isinstance(carrier.get("group_id"), str) or not isinstance(carrier.get("ship"), str)
                or carrier.get("origin") != carrier["before_group"].get("site")
                or not eligible_deck_aircraft(carrier.get("deck_type"), carrier.get("printed_type"), plane.get("code"))
                or "I" in plane["code"]
                or type(cost) is not int or cost not in (0, 1)
                or carrier.get("after_group") != deck_fuel(carrier["before_group"], carrier["ship"], cost)
                or (carrier["target_site"] == carrier["origin"]) != (distance == 0)):
            raise ValueError("Record the operating carrier, mission origin and its exact SMA debit.")
        expected_kind = (deck_mission_type(carrier["printed_type"], "cap") if escort else
                         next((kind for kind in carrier["printed_type"].split("/") if kind and kind[-1] in "ABF"), None)
                         if torpedo else deck_mission_type(carrier["printed_type"], "strike"))
        if plane["type"] != expected_kind or torpedo and "V" not in plane["code"]:
            raise ValueError("Use the reviewed aircraft's eligible type and codes for that naval mission.")
        require_ready_deck(carrier, old, window, plane["wings"], repeat=bool(carrier.get("turnaround")))
    mission = {"kind": "escort" if escort else "naval_unit_bombing", "player_turn": window[:2]}
    if (air["unit_id"] != plane["unit_id"] or (not carrier and not old.get("air_base")) or old.get("mission")
            or new is not None and new.get("last_air_mission") != mission
            or new is not None and any(old.get(key) != new.get(key) for key in old.keys() | new.keys()
                                       if key not in ("last_air_mission", "active_face", "face_assignment", "image_path"))):
        raise ValueError("Record the aircraft expenditure and any verified step loss.")
