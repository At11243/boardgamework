"""National source eligibility from player-reviewed scenario inputs.

R16a 15.Q.1, printed p126 / PDF p128. Rail links represent confirmed
friendly-owned rail connectivity, including paths via intermediate hexes.
"""

from rules.rail import GAUGES


SOURCE_ROSTER = "national_source_roster"
CITY_SIZES = ("Great City", "Major City", "Small City", "Large Town", "Town", "Point of Interest", "None")


def validate_source_roster(row, site_key=tuple):
    if (not isinstance(row, dict) or not isinstance(row.get("nation"), str) or not row["nation"].strip()
            or row.get("gauge") not in GAUGES or type(row.get("complete")) is not bool
            or not isinstance(row.get("citation"), str) or not row["citation"].strip()
            or not isinstance(row.get("cities"), list) or not row["cities"]):
        raise ValueError("Record the nation, rail gauge, original homeland sites and governing source.")
    sites = set()
    cities = []
    for city in row["cities"]:
        if (not isinstance(city, dict) or not isinstance(city.get("name"), str) or not city["name"].strip()
                or city.get("size") not in CITY_SIZES or type(city.get("capital")) is not bool
                or type(city.get("designated")) is not bool):
            raise ValueError("Each source roster site needs a name, printed class, and capital and designation findings.")
        if city.get("external") and (not isinstance(city["external"], str) or not city["external"].strip()
                                     or type(city.get("external_owned")) is not bool):
            raise ValueError("An off-map source needs a scenario reference and a current ownership finding.")
        key = site_key(city.get("site"))
        if key in sites:
            raise ValueError("Record each homeland hex only once.")
        sites.add(key)
        cities.append({**city, "site": list(key)})
    capitals = {city["name"].casefold() for city in cities if city["capital"]}
    designated = {city["name"].casefold() for city in cities if city["designated"]}
    peers = row.get("required_peers")
    if len(capitals) > 1 or (peers is not None and (type(peers) is not int or not 0 <= peers < len(designated))) or (
            peers is None and designated):
        raise ValueError("Record one capital and a valid peer count for any scenario-specific designation.")
    if any(len({(city["size"], city["capital"], city["designated"]) for city in cities
                if city["name"].casefold() == name}) != 1 for name in {city["name"].casefold() for city in cities}):
        raise ValueError("Give every hex of the same city the same class, capital flag and designation.")
    return {**row, "cities": cities}


def source_eligibility(candidate, cities, rail_links, *, capital=None,
                       roster_complete=False, rail_complete=False,
                       political_rule=None, political_rules_checked=False):
    """Return (status, explanation) for one nation's candidate source.

    Cities map stable keys to records with size and friendly ownership.
    Include lost home cities in the roster; omit conquered foreign cities.
    An explicit P&E rule supplies candidate keys and a required peer count.
    """
    if political_rule is None and not political_rules_checked:
        return "unknown", "Check the nation's Political & Economic rules first."
    if political_rule is not None:
        peers, required = political_rule
        peers = set(peers)
    else:
        sizes = CITY_SIZES
        majors = {key for key, city in cities.items() if city.get("size") in ("Major City", "Great City")}
        urban = majors | {key for key, city in cities.items() if city.get("size") == "Small City"}
        if len(majors) >= 3:
            # A reviewed lower bound of three fixes the threshold even
            # when other home cities and off-map areas are still unreviewed.
            peers, required = majors, 2
            if candidate not in cities and not roster_complete:
                return "unknown", "The source city is not yet in the reviewed home-city roster."
            if candidate in cities and cities[candidate].get("size") not in sizes:
                return "unknown", "The source city's settlement size is unresolved."
        elif not roster_complete:
            return "unknown", "The national city roster is incomplete."
        elif any(city.get("size") not in sizes for city in cities.values()):
            return "unknown", "Some settlement sizes are unresolved."
        elif len(urban) <= 1:
            if capital is None:
                return "unknown", "The capital has not been identified."
            peers, required = {capital}, 0
        elif len(majors) >= 2:
            peers, required = majors, 1
        elif not majors:
            peers, required = urban, 1
        else:
            return "unknown", "The default rule does not explicitly cover one Great or Major city with other cities."

    if candidate not in peers:
        return "ineligible", "This location is outside the applicable source list."
    ownership = cities.get(candidate, {}).get("friendly")
    if ownership is not True:
        return ("ineligible" if ownership is False else "unknown"), "The source must be friendly owned."
    connected = {key for key in peers - {candidate}
                 if cities.get(key, {}).get("friendly") is True
                 and frozenset((key, candidate)) in rail_links}
    if len(connected) >= required:
        return "eligible", f"Confirmed {len(connected)} friendly rail-linked peer cities; {required} required."
    peer_owners = [cities.get(key, {}).get("friendly") for key in peers - {candidate}]
    if (political_rule is not None or roster_complete) and sum(owner is not False for owner in peer_owners) < required:
        return "ineligible", f"The nation no longer holds enough peer cities; {required} required."
    unknown_ownership = None in peer_owners
    if not rail_complete or unknown_ownership:
        return "unknown", "Friendly ownership or rail connectivity is incomplete."
    return "ineligible", f"Confirmed {len(connected)} friendly rail-linked peer cities; {required} required."
