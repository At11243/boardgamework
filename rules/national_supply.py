"""National source eligibility from player-reviewed scenario inputs.

R16a 15.Q.1, printed p126 / PDF p128. Rail links represent confirmed
friendly-owned rail connectivity, including paths via intermediate hexes.
"""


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
        if not roster_complete:
            return "unknown", "The national city roster is incomplete."
        if any(city.get("size") not in {"Major City", "Great City", "Small City",
                                      "Large Town", "Town", "Point of Interest", "None"}
               for city in cities.values()):
            return "unknown", "Some settlement sizes are unresolved."
        majors = {key for key, city in cities.items() if city["size"] in ("Major City", "Great City")}
        urban = majors | {key for key, city in cities.items() if city["size"] == "Small City"}
        if len(urban) <= 1:
            if capital is None:
                return "unknown", "The capital has not been identified."
            peers, required = {capital}, 0
        elif len(majors) >= 2:
            peers, required = majors, min(len(majors) - 1, 2)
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
    unknown_ownership = any(cities.get(key, {}).get("friendly") is None for key in peers - {candidate})
    if not rail_complete or unknown_ownership:
        return "unknown", "Friendly ownership or rail connectivity is incomplete."
    return "ineligible", f"Confirmed {len(connected)} friendly rail-linked peer cities; {required} required."
