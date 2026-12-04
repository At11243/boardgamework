"""Find reviewed Rule 3.A.5.b conditions on the campaign map."""
from rules.air_weather import ground_bombing_scale


def ground_bombing_weather(view, target, side):
    conditions = view.evaluate_hex_weather(target)
    weather = (conditions.get("value") or {}).get("weather")
    if weather not in ("G", "P", "S"):
        return None
    distance, naval = None, False
    if weather != "G":
        distances = view.hex_distances({target}, 4)
        definitions = view.load_unit_definitions_lookup()
        distance = min((distances[unit["hex_key"]] for unit in view.units.values() if unit["hex_key"] in distances
                        and not (unit.get("naval_cargo") or unit.get("river_cargo") or unit.get("mission"))
                        and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
                        and definition.get("counter_category") == "Ground unit"
                        and view.campaign_unit_side(definition, unit) == side), default=None)
        if (distance is None or distance > 2) and view.map_definitions.get(target, {}).get("surface") == "Mixed land/water":
            from game.naval_routes import naval_route_state
            from game.naval_task_groups import NavalTaskGroups

            anchors, _ = naval_route_state(view)
            if zone := anchors.get(target):
                groups = NavalTaskGroups(view)
                naval = any(group["zone"] == zone and group["members"] and not group["port"] and groups.group_side(gid) == side
                            for gid, group in groups.states().items())
    review = {"weather": weather, "friendly_distance": distance, "coastal_ntg": naval}
    return {**review, "scale": str(ground_bombing_scale(review))}


def sea_bombing_support(view, zone, side):
    from game.naval_routes import naval_route_state
    from game.naval_task_groups import NavalTaskGroups

    groups = NavalTaskGroups(view)
    if any(row["zone"] == zone and row["members"] and not row["port"] and groups.group_side(uid) == side
           for uid, row in groups.states().items()):
        return True
    anchors, _ = naval_route_state(view)
    definitions = view.load_unit_definitions_lookup()
    return any(anchors.get(site := unit["hex_key"]) == zone and not unit.get("naval_cargo")
               and view.map_definitions.get(site, {}).get("surface") == "Mixed land/water"
               and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
               and definition.get("counter_category") == "Ground unit" and view.campaign_unit_side(definition, unit) == side
               for unit in view.units.values())
