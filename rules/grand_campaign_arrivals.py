"""Published Soviet opening changes and scheduled orders from the Barbarossa OB."""

from dataclasses import dataclass

LENIN_LINK = "soviet-jun-ii-liepaja-lenin"
LENIN_OPENING = "soviet-liepaja-lenin-refit"
LENIN_DESTROYER = "vassal:133:241850"
LENIN_BATTALION = "vassal:133:241777"
LENIN_SITE = ("Map 5", "FB-OG", 62, 50)
LENIN_DESTINATION = "Liepaja OG:1409"
SOVIET_JUNE_II = (1941, 6, "II")
SOVIET_JULY_I = (1941, 7, "I")
SOVIET_JULY_II = (1941, 7, "II")
SOVIET_AUGUST_I = (1941, 8, "I")
SOVIET_NOVEMBER_I = (1941, 11, "I")
SOVIET_NOVEMBER_II = (1941, 11, "II")
SOVIET_JANUARY_I = (1942, 1, "I")
# Soviet OB v1.7 printed pp4, 34, 47 / PDF pp5, 35, 48. These are the pre-conversion counters.
SEPARATE_PARA_RIFLE_BRIGADES = {
    "vassal:133:241157": 1,
    "vassal:133:241158": 2,
    "vassal:133:241159": 3,
    "vassal:133:241160": 4,
    "vassal:133:241161": 5,
}
JULY_II_CAVALRY_DISBAND = {"vassal:133:240101": "6K Chongar", "vassal:133:240118": "36K"}
JULY_II_DISBAND_REFERENCE = "Soviet OB v1.7, printed p. 27 / PDF p. 28 · July II cavalry disbanding"
NOVEMBER_I_SOR = "vassal:133:241776"
NOVEMBER_I_POLICE = {
    "vassal:133:241588": "Baltic BD", "vassal:133:241589": "Belarus",
    "vassal:133:241590": "Black Sea", "vassal:133:241591": "Chisinau",
    "vassal:133:241592": "Finnish", "vassal:133:241593": "Leningrad",
    "vassal:133:241594": "Moldovia", "vassal:133:241595": "Murmansk",
    "vassal:133:241596": "Ukraine",
}
NOVEMBER_I_WITHDRAWALS = {NOVEMBER_I_SOR: "SOR (VMF)", **NOVEMBER_I_POLICE}
NOVEMBER_I_ENGINEER_REFERENCE = "Soviet OB v1.7, printed p. 38 / PDF p. 39 · Engineer conversion"
# The matching battalion and regiment catalogue entries, in printed OB order.
NOVEMBER_I_ENGINEERS = {
    f"vassal:133:{battalion}": (number, f"vassal:133:{battalion + 19}")
    for battalion, number in enumerate((8, 9, 10, 12, 20, 21, 22, 23, 25, 27, 29, 31, 32, 33, 37, 38, 45, 51), 241049)
}
REVERSIBLE_ENGINEERS = {target: source for source, (number, target) in NOVEMBER_I_ENGINEERS.items()
                        if number in (20, 33, 37, 38, 45)}
JULY_II_MECH_SOURCES = {"vassal:133:240190": "204m", "vassal:133:240191": "205m"}
JULY_II_MECH_TARGETS = {"vassal:133:241007": "585", "vassal:133:241009": "700", "vassal:133:241006": "577"}
JULY_II_MECH_REFERENCE = "Soviet OB v1.7, printed p. 27 / PDF p. 28 · July II mechanised conversions"
STRASHNY_TYPE = "vassal:133:241901"
LENINGRAD_PORT = ("Map 5", "FB-PG", 47, 73)
STRASHNY_LABEL = "Commission DD Strashny · Leningrad"
STRASHNY_COMMISSION = {"due": list(SOVIET_JUNE_II), "reference": "Soviet OB v1.7, printed p. 24 / PDF p. 25 · DD Strashny"}
STATNY_TYPE = "vassal:133:241897"
STATNY_COMMISSION = {"due": list(SOVIET_JULY_I), "reference": "Soviet OB v1.7, printed p. 26 / PDF p. 27 · DD Statny"}
LENINGRAD_COMMISSIONS = {
    STRASHNY_TYPE: ("DD Strashny", STRASHNY_COMMISSION),
    STATNY_TYPE: ("DD Statny", STATNY_COMMISSION),
}
LENIN_REFERENCE = f"Soviet OB v1.7, printed p. 24 / PDF p. 25 · Static Battalion Lenin · {LENIN_DESTINATION}"
SEVASTOPOL = ("Map 11", "FB-QE", 3, 83)
ARCHANGELSK = ("Map 5", "FB-QH", 20, 95)
MOLOTOVSK = ("Map 5", "FB-QH", 21, 93)
POLYARNY = ("Map 2", "FB-PH", 73, 78)
POLYARNY_LABEL = "Polyarny PH:2724"
OB_NAVAL_READINESS = "ob_naval_readiness"


def november_withdrawal_source(type_id):
    if type_id == NOVEMBER_I_SOR:
        return "red navy (vmf)", "Soviet OB v1.7, printed p. 38 / PDF p. 39 · SOR removal"
    if type_id in NOVEMBER_I_POLICE:
        return "nkvd", "Soviet OB v1.7, printed p. 39 / PDF p. 40 · NKVD police disbanding"
    raise ValueError("Choose a listed Soviet November I withdrawal.")


@dataclass(frozen=True)
class ReadinessOrder:
    opening_id: str
    type_id: str
    readiness: str | None
    instruction: str
    due: tuple
    printed_page: int
    site: tuple = SEVASTOPOL
    port_label: str = "Sevastopol QE:0219"
    resulting_readiness: str | None = None

    @property
    def history_key(self):
        return self.opening_id, self.due

    @property
    def label(self):
        return f"{self.instruction} · {self.port_label}"

    @property
    def reference(self):
        return f"Soviet OB v1.7, printed p. {self.printed_page} / PDF p. {self.printed_page + 1} · {self.label}"


SEVASTOPOL_ORDERS = (
    ReadinessOrder("soviet-sevastopol-bodry", "vassal:133:241833", "refit_and_repair",
                   "Complete refit for DD Bodry", SOVIET_JUNE_II, 24),
    ReadinessOrder("soviet-sevastopol-sposobny", "vassal:133:241895", "work_up",
                   "End work-up for DD Sposobny", SOVIET_JUNE_II, 24),
    ReadinessOrder("soviet-sevastopol-bditelnyy", "vassal:133:241830", "refit_and_repair",
                   "Complete refit and repair for DD Bditelnyy", (1941, 10, "I"), 36),
    ReadinessOrder("soviet-sevastopol-zehleznyakov", "vassal:133:241910", "refit_and_repair",
                   "Complete refit for DD Zehleznyakov", (1941, 10, "I"), 37),
)
URITSKIY_ORDER = ReadinessOrder("soviet-archangel-uritskiy", "vassal:133:241906", "refit_and_repair",
                               "Complete refit for DD Uritskiy", SOVIET_JUNE_II, 24, ARCHANGELSK, "Archangelsk QH:1301")
MOLOTOVSK_ORDERS = (
    ReadinessOrder("soviet-molotovsk-sokrushitelnyy", "vassal:133:241892", "refit",
                   "Complete refit for DD Sokrushitelnyy", SOVIET_JULY_I, 27, MOLOTOVSK, "Molotovsk QH:1200"),
    ReadinessOrder("soviet-molotovsk-grozny", "vassal:133:241843", "refit",
                   "Complete refit for DD Grozny", SOVIET_JULY_II, 29, MOLOTOVSK, "Molotovsk QH:1200"),
)
BODRY_LAA_ORDERS = (
    ReadinessOrder("soviet-sevastopol-bodry", "vassal:133:241833", None,
                   "Begin DD Bodry's light AA refit", SOVIET_JULY_II, 29, resulting_readiness="refit"),
    ReadinessOrder("soviet-sevastopol-bodry", "vassal:133:241833", "refit",
                   "Complete DD Bodry's light AA refit", SOVIET_AUGUST_I, 31),
)
GROMKIY_ORDERS = (
    ReadinessOrder("soviet-polyarny-gromkiy", "vassal:133:241842", None,
                   "Begin DD Gromkiy's refit", SOVIET_NOVEMBER_I, 39, POLYARNY, POLYARNY_LABEL,
                   resulting_readiness="refit"),
    ReadinessOrder("soviet-polyarny-gromkiy", "vassal:133:241842", "refit",
                   "Complete DD Gromkiy's refit", SOVIET_NOVEMBER_II, 40, POLYARNY, POLYARNY_LABEL),
)
GROMKIY_WINTER_ORDERS = (
    ReadinessOrder("soviet-polyarny-gromkiy", "vassal:133:241842", None,
                   "Begin DD Gromkiy's winter refit", SOVIET_JANUARY_I, 44, POLYARNY, POLYARNY_LABEL,
                   resulting_readiness="refit"),
    ReadinessOrder("soviet-polyarny-gromkiy", "vassal:133:241842", "refit",
                   "Complete DD Gromkiy's winter refit", (1942, 2, "I"), 46, POLYARNY, POLYARNY_LABEL),
)
NORTHERN_WINTER_REFITS = (
    ReadinessOrder("soviet-polyarny-kuibishev", "vassal:133:241849", None,
                   "Begin DD Valerian Kuibishev's refit", (1942, 1, "II"), 45, POLYARNY, POLYARNY_LABEL,
                   resulting_readiness="refit"),
    ReadinessOrder("soviet-polyarny-kuibishev", "vassal:133:241849", "refit",
                   "Complete DD Valerian Kuibishev's refit", (1942, 2, "I"), 46, POLYARNY, POLYARNY_LABEL),
    ReadinessOrder("soviet-polyarny-gremyashchy", "vassal:133:241841", None,
                   "Begin DD Gremyashchy's refit", (1942, 2, "I"), 46, POLYARNY, POLYARNY_LABEL,
                   resulting_readiness="refit"),
    ReadinessOrder("soviet-polyarny-gremyashchy", "vassal:133:241841", "refit",
                   "Complete DD Gremyashchy's refit", (1942, 2, "II"), 48, POLYARNY, POLYARNY_LABEL),
    ReadinessOrder("soviet-molotovsk-sokrushitelnyy", "vassal:133:241892", None,
                   "Begin DD Sokrushitelnyy's Polyarny refit", (1942, 2, "II"), 48, POLYARNY, POLYARNY_LABEL,
                   resulting_readiness="refit"),
    ReadinessOrder("soviet-molotovsk-sokrushitelnyy", "vassal:133:241892", "refit",
                   "Complete DD Sokrushitelnyy's Polyarny refit", (1942, 3, "I"), 49, POLYARNY, POLYARNY_LABEL),
)
READINESS_ORDERS = (*SEVASTOPOL_ORDERS, URITSKIY_ORDER, *MOLOTOVSK_ORDERS, *BODRY_LAA_ORDERS,
                    *GROMKIY_ORDERS, *GROMKIY_WINTER_ORDERS, *NORTHERN_WINTER_REFITS)


def apply_naval_readiness_order(ship, order):
    if (ship.get("type_id") != order.type_id or ship.get("opening_entry_id") != order.opening_id
            or tuple(ship.get("hex_key") or ()) != order.site):
        raise ValueError(f"The order requires the matching at-start destroyer in {order.port_label}.")
    if ship.get("naval_readiness") != order.readiness:
        raise ValueError("The destroyer is no longer in the opening readiness state specified by this order.")
    if any(ship.get(field) for field in ("naval_task_group", "naval_cargo", "mission", "naval_port_work")):
        raise ValueError("Resolve the destroyer's active naval assignment or port work before recording this order.")
    if order.resulting_readiness is not None:
        return {**ship, "naval_readiness": order.resulting_readiness}
    return {key: value for key, value in ship.items() if key != "naval_readiness"}


def uritskiy_transfer_status(entries):
    """Follow this instance from its OB refit through ordinary naval task-group movement."""
    refit_turn = uid = None
    departed = False
    for entry in entries:
        row = entry.get("payload")
        if entry["kind"] == OB_NAVAL_READINESS and row["opening_id"] == URITSKIY_ORDER.opening_id:
            uid = row["counter_changes"][0]["unit_id"]
            refit_turn = row["window"][0]
        elif uid and entry["kind"] == "naval_task_group" and row["before_group"] and row["side"] == "allied":
            before, after = row["before_group"], row["after_group"]
            if before["site"] == after["site"] or uid not in after["members"]:
                continue
            departed |= before["port"] and tuple(before["site"]) == ARCHANGELSK
            if departed and after["port"] and tuple(after["site"]) == POLYARNY:
                return "arrived" if row["window"][0] == refit_turn else "arrived_late"
    if uid:
        return "departed" if departed else "pending"
    return None


def require_lenin_at_liepaja(ship):
    if (not isinstance(ship, dict) or ship.get("type_id") != LENIN_DESTROYER
            or ship.get("opening_entry_id") != LENIN_OPENING
            or tuple(ship.get("hex_key") or ()) != LENIN_SITE):
        raise ValueError("The linked OB entry needs the at-start DD Lenin at Liepaja.")
    if any(ship.get(field) for field in ("naval_task_group", "naval_cargo", "mission", "naval_port_work")):
        raise ValueError("End DD Lenin's live naval operations before applying the linked OB entry.")
