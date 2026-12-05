"""Railway legs for mixed service supply under R16a 15.F and 15.M."""

from game.supply_profiles import entries, supply_terms
from rules.supply_profiles import SupplyProfileLedger


class RegionalServiceRail:
    def __init__(self, view, profile, purpose):
        self.view, self.profile, self.purpose = view, profile, purpose
        self.policy = profile["payload"]
        turn = view.movement_window()[0]
        ledger = SupplyProfileLedger(entries(view))
        self.gauges = sorted({record["gauge"] for (reserved_turn, _), record in ledger.rail.items()
                              if reserved_turn == turn and record["profile_id"] == profile["action_id"]})

    def leg(self, start, destination, *, gauge=None):
        stage = {"east_prussia": 0, "aoi": 1, "india": 1}.get(self.policy["exception"])
        gauges = self.gauges if gauge is None else (gauge,) if gauge in self.gauges else ()
        for route_gauge in gauges:
            trace = self.view.trace_counter_supply(
                None, start, site_nation=self.policy["nation"], target_override=destination, route_kind="rsr",
                allowance=40, rail_stage=stage, rail_gauge=route_gauge, profile_leg=True,
            )
            if not trace.found or len(trace.path) < 2:
                continue
            try:
                _, network = supply_terms(self.view, self.profile, "mixed", trace.path, "General", {}, 0,
                                          general_purpose=self.purpose, rail_gauge=route_gauge)
            except ValueError:
                continue
            return {"kind": "rsr", "carrier": None, "network": network, "gauge": route_gauge,
                    "path": [list(site) for site in trace.path], "sp": None}
        return None
