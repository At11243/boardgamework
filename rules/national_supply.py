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
        sizes = {"Major City", "Great City", "Small City", "Large Town", "Town", "Point of Interest", "None"}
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
