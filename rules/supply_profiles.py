"""Campaign supply systems and use records under R16a 15.C–F."""

from rules.foundations import to_fraction
from rules.distribution import quartermaster_allocations


SUPPLY_PROFILE = "supply_system_profile"
SUPPLY_FUND = "supply_system_funding"
SUPPLY_RAIL = "supply_system_rail"
SUPPLY_USE = "supply_system_use"

SYSTEMS = {"continental": "Continental", "qm": "Overseas with quartermasters",
           "no_qm": "Overseas without quartermasters", "exception": "Regional rail exception"}

EXCEPTIONS = {
    "east_prussia": ("East Prussia", "15.F.1", "Germany", ()),
    "norway": ("Norway", "15.F.2", "Germany", ("Oslo",)),
    "libya": ("Libya", "15.F.3", None, ("Tripoli", "Benghazi")),
    "aoi": ("Italian East Africa", "15.F.4.a", "Italy", ("Massawa", "Addis Ababa")),
    "north_africa": ("French North Africa", "15.F.4.b", None, ()),
    "egypt": ("Egypt, Sudan and Palestine", "15.F.4.c", "United Kingdom", ()),
    "east_africa": ("Kenya and Uganda", "15.F.4.d", "United Kingdom", ()),
    "burma": ("Burma", "15.F.4.e", None, ("Rangoon", "Mandalay")),
    "malaya": ("Malaya", "15.F.4.f", None, ("Kuala Lumpur", "Singapore")),
    "sumatra": ("Sumatra", "15.F.4.g", None, ()),
    "java": ("Java", "15.F.4.g", None, ()),
    "thailand": ("Thailand", "15.F.4.h", None, ("Bangkok", "Chiang Mai")),
    "vietnam": ("Vietnam", "15.F.4.i", None, ()),
    "cambodia": ("Cambodia", "15.F.4.i", None, ("Phnom Penh", "Sihanoukville")),
    "ceylon": ("Ceylon", "15.F.4.j", None, ("Trincomalee", "Colombo")),
    "india": ("Calcutta and Dhaka to Assam", "15.F.4.k", None, ()),
}

MODES = {
    "continental": ("msr", "qmsr", "asr"),
    "qm": ("qmsr", "rvsr", "asr", "mixed"),
    "no_qm": ("port_msr", "rsr_st", "rsr_gsp", "overseas_ferry"),
    "exception": ("rsr_st", "rsr_gsp", "rsr_local", "mixed"),
}


def route_allowed(profile, mode, *, optional=False):
    if mode == "los":
        return True
    return mode in MODES[profile] and (profile != "no_qm" or optional)


def air_dropped_general(unit, window):
    supply = unit.get("ground_supply", {})
    return (supply.get("player_turn") == window[:2] and supply.get("status") == "E1"
            and supply.get("profile_mode") == "asr")


def validate_system_event(kind, row, site_key=tuple):
    if (not isinstance(row, dict) or not isinstance(row.get("nation"), str) or not row["nation"].strip()
            or row.get("side") not in ("axis", "allied") or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record a supply nation, side and reviewed authority.")
    row = {**row, "site": list(site_key(row.get("site")))}
    if kind == SUPPLY_PROFILE:
        system = row.get("system")
        exception = row.get("exception")
        if system not in SYSTEMS or (system == "exception") != (exception in EXCEPTIONS) or (
                system != "exception" and exception is not None):
            raise ValueError("Select one supply system and its applicable regional exception.")
        objectives = row.get("objectives", [])
        if not isinstance(objectives, list) or any(type(row.get(key, False)) is not bool for key in ("general_rqm", "high_rail_connected")):
            raise ValueError("Record reviewed exception locations and operating conditions.")
        return {**row, "objectives": [list(site_key(site)) for site in objectives]}
    turn = row.get("window")
    if (not isinstance(turn, list) or len(turn) != 3 or type(turn[0]) is not int or turn[0] < 1
            or type(turn[1]) is not int or turn[1] not in (0, 1)
            or turn[2] not in ("initial_supply_and_events", "initial_administration", "combat_declare_all_attacks")):
        raise ValueError("The supply decision must identify its Player Turn and supply window.")
    if not isinstance(row.get("profile_id"), str) or not row["profile_id"]:
        raise ValueError("Record the active source profile for this decision.")
    if kind == SUPPLY_FUND:
        if row.get("purpose") not in ("general", "offensive", "air", "naval") or turn[2] == "combat_declare_all_attacks":
            raise ValueError("Fund the source for the intended use during the Initial Phase.")
    elif kind == SUPPLY_RAIL:
        if (not isinstance(row.get("network"), str) or not row["network"] or turn[2] == "combat_declare_all_attacks"):
            raise ValueError("Commit the reviewed railway to supply during the Initial Phase.")
        if "network_site" in row:
            row["network_site"] = list(site_key(row["network_site"]))
    elif kind == SUPPLY_USE:
        if (row.get("mode") not in {mode for modes in MODES.values() for mode in modes}
                or row.get("status") not in ("General", "Offensive", "E1", "E2") or row.get("phasing_side") not in ("axis", "allied")):
            raise ValueError("Record a supported supply route and its actual finding.")
        if (row["mode"] == "overseas_ferry" and row["status"] not in ("E1", "E2")
                or row["status"] == "E2" and row["mode"] != "overseas_ferry"
                or row["status"] == "E1" and row["mode"] not in ("asr", "overseas_ferry")):
            raise ValueError("Use the applicable overextension grade for this supply leg.")
        if to_fraction(row.get("gsp")) < 0 or to_fraction(row.get("sp")) <= 0:
            raise ValueError("Record the supplied stacking points and any GSP debit.")
        if (row["status"] == "Offensive") != (turn[2] == "combat_declare_all_attacks"):
            raise ValueError("Record General Supply in the Initial Phase and Offensive Supply at combat declaration.")
        if not isinstance(row.get("unit_id"), str) or not isinstance(row.get("route"), str) or not row["route"].strip():
            raise ValueError("Record the recipient and route evidence.")
        if not isinstance(row.get("qm_limits"), dict) or any(not isinstance(uid, str) or not uid
                or limit is not None and to_fraction(limit) <= 0 for uid, limit in row["qm_limits"].items()):
            raise ValueError("Record each quartermaster’s applicable capacity.")
        pools = row.get("qm_pools", [])
        if not isinstance(pools, list) or any(not isinstance(pool, list) or len(pool) < 2
                or any(not isinstance(qm, str) or qm not in row["qm_limits"] for qm in pool) for pool in pools):
            raise ValueError("Record only verified co-located Quartermasters in a capacity pool.")
        pooled = [qm for pool in pools for qm in pool]
        if len(set(pooled)) != len(pooled):
            raise ValueError("A Quartermaster can join only one capacity pool on a route.")
        if type(row.get("local_stock")) is not bool or row["local_stock"] and row["mode"] not in ("port_msr", "rvsr", "mixed"):
            raise ValueError("The local GSP source must use the applicable port, airbase or River QM route.")
        if any(row.get(role) is not None and not isinstance(row[role], str) for role in ("army_id", "corps_id")):
            raise ValueError("Record verified HQ identities for the profiled route.")
        chain = row.get("distribution")
        if chain is not None and (not isinstance(chain, dict)
                or not isinstance(chain.get("source"), str) or not chain["source"]
                or type(chain.get("terminal_moving")) is not bool
                or chain.get("army_group_id") is not None and not isinstance(chain["army_group_id"], str)):
            raise ValueError("Record a terminal or stock source and its current distribution capacity.")
    return row


class SupplyProfileLedger:
    """Resolve active profiles and keep one funding record per purpose and source."""

    def __init__(self, entries=()):
        self.profiles, self.funding, self.rail = {}, {}, {}
        self.recipients, self.qm_load, self.hqs = set(), {}, {}
        for entry in entries:
            if entry["kind"] not in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE):
                continue
            kind, row = entry["kind"], entry["payload"]
            key = row["nation"], tuple(row["site"])
            if kind == SUPPLY_PROFILE:
                self.profiles[key] = entry
                continue
            profile = self.profiles.get(key)
            if not profile or profile["action_id"] != row["profile_id"] or profile["payload"]["side"] != row["side"]:
                raise ValueError("The supply decision does not match the active source profile.")
            system = profile["payload"]["system"]
            stamp = (*key, *row["window"][:2])
            if kind == SUPPLY_FUND:
                key_purpose = (*stamp, row["purpose"])
                if system == "continental" or key_purpose in self.funding:
                    raise ValueError("An overseas source can be funded once per purpose in its Player Turn.")
                if row["purpose"] in ("offensive", "naval") and (*stamp, "general") not in self.funding:
                    raise ValueError("Additional LP funding requires the current General Supply expenditure.")
                self.funding[key_purpose] = row["profile_id"]
            elif kind == SUPPLY_RAIL:
                rail_key = row["window"][0], row["network"]
                if system not in ("no_qm", "exception") or rail_key in self.rail:
                    raise ValueError("This network already has an exclusive supply commitment or uses an incompatible profile.")
                self.rail[rail_key] = row
            else:
                if not route_allowed(system, row["mode"], optional=True):
                    raise ValueError("The recorded route is outside this supply profile.")
                paid = self.paid(profile, row["window"], row["phasing_side"], "general")
                offensive = self.paid(profile, row["window"], row["phasing_side"], "offensive")
                if (row["mode"].startswith("rsr") or row.get("network")) and self.rail.get(
                        (row["window"][0], row.get("network")), {}).get("profile_id") != row["profile_id"]:
                    raise ValueError("The recorded RSR needs its exclusive network commitment.")
                amount, gsp = to_fraction(row["sp"]), to_fraction(row["gsp"])
                gsp_required = row["mode"] == "rsr_gsp" or row["local_stock"] or row["mode"] == "overseas_ferry" and not paid
                local = row["mode"] == "rsr_local" and system == "exception" and profile["payload"]["exception"] not in (
                    "norway", "egypt", "east_africa")
                if gsp and row["phasing_side"] != row["side"]:
                    raise ValueError("Only the phasing side can expend GSPs.")
                if gsp != (amount if gsp_required else 0) or (system != "continental" and not gsp_required and not local and (
                        not paid or row["status"] == "Offensive" and not offensive)):
                    raise ValueError("The route needs the applicable source funding or one GSP per stacking point.")
                recipient = (*row["window"][:2], row["unit_id"], row["status"] == "Offensive")
                if recipient in self.recipients:
                    raise ValueError("That unit already used a profiled route for this purpose in the Player Turn.")
                self.recipients.add(recipient)
                if system == "qm":
                    armies, corps = self.hqs.setdefault(stamp, (set(), set()))
                    if row.get("army_id"):
                        armies.add(row["army_id"])
                    if row.get("corps_id"):
                        corps.add(row["corps_id"])
                    if armies & corps:
                        raise ValueError("An HQ cannot serve as both Army and Corps HQ for this source in the same Player Turn.")
                    if len(armies) > 1 or len(corps) > 4:
                        raise ValueError("An overseas terminal supports one Army HQ and up to four Corps HQs.")
                stamp = row["window"][:2]
                attacking = row["status"] == "Offensive"
                limits = {qm: to_fraction(limit) if limit is not None else None for qm, limit in row["qm_limits"].items()}
                current = {qm: self.qm_load.get((*stamp, qm, attacking), 0) for qm in limits}
                allocations = quartermaster_allocations(limits, row.get("qm_pools", ()), current, amount)
                for qm, used in allocations.items():
                    self.qm_load[(*stamp, qm, attacking)] = current[qm] + used

    def paid(self, profile, window, phasing, purpose):
        row = profile["payload"]
        turn, player = window[:2]
        if phasing != row["side"]:
            turn, player = (turn, 0) if player else (turn - 1, 1)
        key = row["nation"], tuple(row["site"]), turn, player, purpose
        return self.funding.get(key) == profile["action_id"]
