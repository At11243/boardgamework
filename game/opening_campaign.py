"""Ordered deployment and durable fortified-region results for the historical opening."""
from fractions import Fraction

from game.action_history import append_event
from rules.opening_setup import (
    OPENING_STAGES, fortified_region_result, opening_destination_key, opening_destinations,
    opening_step, validate_fortified_region_event,
)


class OpeningCampaign:
    def __init__(self, opening, view):
        self.opening = opening
        self.view = view

    @property
    def state(self):
        return self.view.campaign_metadata.get("opening_setup")

    @property
    def stage(self):
        return self.state["stage"] if self.state is not None else None

    def start(self):
        if self.state is None:
            if not self.view.board_records or not self.view.opening_window_available():
                raise ValueError("Guided setup starts on the campaign map before the first June II 1941 turn.")
            if self.view.history_blocked():
                raise ValueError("Finish the active movement or map editing tool before starting setup.")
            self.view.campaign_metadata["opening_setup"] = {"stage": 2, "fortified_regions": {}}

    def can_choose(self, row):
        return self.stage is not None and not row.get("fortified_region") and opening_step(row) == self.stage

    def remaining_choices(self):
        return [row for row in self.opening["placements"]
                if self.can_choose(row) and
                self.view.opening_placement_status(row)[0] in ("Choose hex", "Choose location")]

    def result(self, row):
        if self.state is None:
            return None
        return self.state["fortified_regions"].get(row["id"])

    def run_stage(self):
        placed, rolls, pending = [], [], []
        if self.stage is None or self.stage == "complete":
            return placed, rolls, pending
        rows = [row for row in self.opening["placements"] if opening_step(row) == self.stage]
        rows.sort(key=lambda row: not bool(row.get("airfield_capacity")))
        view = self.view
        already_blocked = view.blockSignals(True)
        try:
            for row in rows:
                try:
                    if self.stage == "ur":
                        result = self.resolve_fortified_region(row)
                        if result is not None:
                            rolls.append((row, result))
                        saved = self.result(row)
                        if saved is None:
                            pending.append(row)
                        elif saved["outcome"] != "removed":
                            if view.opening_placement_status(row)[0] != "Placed":
                                pending.append(row)
                            elif result is not None:
                                placed.append(row)
                    elif (not row.get("placement_choice") and len(opening_destinations(row)) == 1
                          and (status := view.opening_placement_status(row)[0]) != "Placed"):
                        if status == "Ready":
                            view.place_opening_entry(row, opening=self.opening)
                            placed.append(row)
                        else:
                            pending.append(row)
                except (OSError, ValueError, KeyError):
                    pending.append(row)
        finally:
            view.blockSignals(already_blocked)
        if placed or rolls:
            view.stack_changed.emit()
            view.history_changed.emit()
        return placed, rolls, pending

    def advance(self):
        if self.view.history_blocked():
            raise ValueError("Finish the active movement or map editing tool before advancing setup.")
        stages = tuple(OPENING_STAGES)
        if self.stage in stages[:-1]:
            old_stage = self.stage
            self.state["stage"] = stages[stages.index(self.stage) + 1]
            if self.stage == "complete" and not self.view.turn_state["weather_determined"]:
                try:
                    self.view.roll_turn_weather()
                except ValueError:
                    self.state["stage"] = old_stage
                    raise
        return self.run_stage()

    def resolve_fortified_region(self, row):
        if self.stage != "ur" or row.get("unresolved"):
            return None
        procedure = row["fortified_region"]
        faces = procedure["faces"]
        variants = {outcome: {**row, **face} for outcome, face in faces.items()}
        previous = self.result(row)
        if previous is not None:
            validate_fortified_region_event(previous)
            history = self.view.action_history
            if not any(entry["kind"] == "opening_ur" and entry["payload"]["entry_id"] == row["id"]
                       for entry in history["entries"][:history["cursor"]]):
                append_event(history, "opening_ur", previous, f"{row['unit']} · {fortified_region_summary(previous)}")
            if previous["outcome"] != "removed":
                variant = variants[previous["outcome"]]
                if self.view.opening_placement_status(variant)[0] == "Ready":
                    self.view.place_opening_entry(variant, opening=self.opening)
            return None
        if set(variants) != {"stronger", "weaker"} or any(
                self.view.opening_placement_status(variant)[0] != "Ready" for variant in variants.values()):
            return None
        roll = self.view.dice_service.roll("1D10", purpose=f"Opening fortified region · {row['unit']}")
        result = {"entry_id": row["id"], **fortified_region_result(roll, procedure["group"])}
        description = fortified_region_summary(result)
        append_event(self.view.action_history, "opening_ur", result, f"{row['unit']} · {description}")
        self.state["fortified_regions"][row["id"]] = result
        if result["outcome"] != "removed":
            self.view.place_opening_entry(variants[result["outcome"]], opening=self.opening)
        return result

    def choose(self, row, option):
        if not self.can_choose(row) or not (row.get("placement_choice") or len(opening_destinations(row)) > 1):
            return False
        destination = opening_destination_key(option)
        if self.view.opening_placement_status(row, destination)[0] != "Ready":
            return False
        self.view.place_opening_entry(row, destination, opening=self.opening)
        return True

    def infantry_srp(self):
        history = self.view.action_history
        by_region = {entry["payload"]["entry_id"]: entry["payload"]
                     for entry in history["entries"][:history["cursor"]] if entry["kind"] == "opening_ur"}
        return sum((Fraction(roll["infantry_srp"]) for roll in by_region.values()), Fraction(0))


def fortified_region_summary(result):
    label = {"removed": "F · removed, +¼ Infantry SRP", "weaker": "F* · weaker face",
             "stronger": "S · stronger face"}[result["outcome"]]
    return (f"1D10 {result['roll']['value']} {result['modifier']:+d} (Group {result['group']}) "
            f"= {result['total']} · {label}")
