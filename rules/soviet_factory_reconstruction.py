"""R16a 17.C.10.g.vii, printed p159 / PDF p161."""

from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction
from rules.rail_capacity import SOVIET_FACTORY_CAPTURE


FACTORY_RECONSTRUCTION = "soviet_factory_reconstruction"


def factory_lead_time(roll):
    return 6 if roll <= 2 else 12 if roll <= 6 else 24


def factory_duration(capacity):
    duration = 12 * to_fraction(capacity)
    if duration <= 0 or duration.denominator != 1:
        raise ValueError("Use a positive printed capacity that corresponds to whole reconstruction turns.")
    return int(duration)


class FactoryReconstructionLedger:
    def __init__(self, entries):
        self.losses, self.projects = {}, {}
        self.gcp = Fraction()
        self.gulag = defaultdict(Fraction)
        self.engineers, self.credits = set(), set()
        for entry in entries:
            kind = entry["kind"]
            if kind == SOVIET_FACTORY_CAPTURE and entry["payload"]["side"] == "axis":
                self.losses[entry["action_id"]] = entry["payload"]
            elif kind == FACTORY_RECONSTRUCTION:
                self.apply(entry["payload"])

    def apply(self, row):
        operation, turn = row["operation"], row["window"][0]
        if operation == "credit":
            stamp = turn, row["ruling"].casefold()
            if stamp in self.credits:
                raise ValueError("This reconstruction resource evidence was already posted for the Game Turn.")
            self.credits.add(stamp)
            self.gcp += to_fraction(row["gcp"])
            self.gulag[turn] += to_fraction(row["gulag"])
            return
        loss_id = row["loss_id"]
        lost = self.losses.get(loss_id)
        if not lost or lost["window"][0] > turn:
            raise ValueError("Choose a previously recorded Soviet factory loss.")
        project = self.projects.get(loss_id)
        if operation == "plan":
            if project is not None or row["ready"] != lost["window"][0] + factory_lead_time(row["roll"]["value"]):
                raise ValueError("A factory loss gets one rebuild plan and its recorded D10 lead time.")
            self.projects[loss_id] = {**row, "elapsed": 0, "last_paid": None, "completed": False}
            return
        if (not project or project["completed"] or turn < project["ready"]
                or project["last_paid"] is not None and turn <= project["last_paid"]):
            raise ValueError("Work starts on the plan's ready turn and can be paid once per Game Turn.")
        cost = to_fraction(project["capacity"])
        if self.gcp < cost:
            raise ValueError(f"Deposit {cost} Lend-Lease general CP per construction turn.")
        engineers = {(turn, uid) for uid in row["engineers"]}
        if row["labour"] == "gulag":
            if self.gulag[turn] < 2:
                raise ValueError("Construction requires two reviewed Gulag worker points this turn.")
            self.gulag[turn] -= 2
        elif self.engineers & engineers:
            raise ValueError("These engineers have already worked on reconstruction this Game Turn.")
        self.engineers.update(engineers)
        self.gcp -= cost
        project["elapsed"] += 1
        project["last_paid"] = turn
        complete = project["elapsed"] == factory_duration(cost)
        if complete != bool(row["counter_changes"]):
            raise ValueError("Only the final paid reconstruction turn emplaces the replacement factory.")
        if complete:
            after = row["counter_changes"][0]["after"]
            old = lost["counter_changes"][0]["before"]
            if (after["unit_id"] == old["unit_id"] or after["type_id"] != old["type_id"]
                    or after.get("factory_reconstructed_capacity") != project["capacity"]
                    or (tuple(after["hex_key"]) if after["hex_key"] is not None else None)
                    != (tuple(project["site"]) if project["site"] is not None else None)
                    or after.get("off_map_location") != project.get("off_map_location")):
                raise ValueError("Emplace the replacement factory at its reviewed location with the planned capacity.")
            project["completed"] = True


def reconstructed_engineers(view, turn):
    history = view.action_history
    return {uid for entry in history["entries"][:history["cursor"]] if entry["kind"] == FACTORY_RECONSTRUCTION
            and entry["payload"]["operation"] == "work" and entry["payload"]["window"][0] == turn
            for uid in entry["payload"]["engineers"]}
