"""Published Soviet opening changes and June II orders from the Barbarossa OB."""

from dataclasses import dataclass

LENIN_LINK = "soviet-jun-ii-liepaja-lenin"
LENIN_OPENING = "soviet-liepaja-lenin-refit"
LENIN_DESTROYER = "vassal:133:241850"
LENIN_BATTALION = "vassal:133:241777"
LENIN_SITE = ("Map 5", "FB-OG", 62, 50)
LENIN_DESTINATION = "Liepaja OG:1409"
SOVIET_JUNE_II = (1941, 6, "II")
STRASHNY_TYPE = "vassal:133:241901"
LENINGRAD_PORT = ("Map 5", "FB-PG", 47, 73)
STRASHNY_LABEL = "Commission DD Strashny · Leningrad"
STRASHNY_COMMISSION = {"due": list(SOVIET_JUNE_II), "reference": "Soviet OB v1.7, printed p. 24 / PDF p. 25 · DD Strashny"}
LENIN_REFERENCE = f"Soviet OB v1.7, printed p. 24 / PDF p. 25 · Static Battalion Lenin · {LENIN_DESTINATION}"
SEVASTOPOL = ("Map 11", "FB-QE", 3, 83)
ARCHANGELSK = ("Map 5", "FB-QH", 20, 95)
POLYARNY = ("Map 2", "FB-PH", 73, 78)
POLYARNY_LABEL = "Polyarny PH:2724"
OB_NAVAL_READINESS = "ob_naval_readiness"


@dataclass(frozen=True)
class ReadinessOrder:
    opening_id: str
    type_id: str
    readiness: str
    instruction: str
    due: tuple
    printed_page: int
    site: tuple = SEVASTOPOL
    port_label: str = "Sevastopol QE:0219"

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
READINESS_ORDERS = (*SEVASTOPOL_ORDERS, URITSKIY_ORDER)


def complete_opening_naval_readiness(ship, order):
    if (ship.get("type_id") != order.type_id or ship.get("opening_entry_id") != order.opening_id
            or tuple(ship.get("hex_key") or ()) != order.site):
        raise ValueError(f"The order requires the matching at-start destroyer in {order.port_label}.")
    if ship.get("naval_readiness") != order.readiness:
        raise ValueError("The destroyer is no longer in the opening readiness state specified by this order.")
    if any(ship.get(field) for field in ("naval_task_group", "naval_cargo", "mission", "naval_port_work")):
        raise ValueError("Resolve the destroyer's active naval assignment or port work before recording this order.")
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
