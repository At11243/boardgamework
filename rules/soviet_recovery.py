"""Soviet weather CEV, food supply and manpower (R16a 17.C.10.h.ii, k.iii, l.vi.10)."""

from dataclasses import dataclass
from fractions import Fraction

from rules.foundations import to_fraction


SOVIET_RECOVERY = "soviet_recovery"
SOVIET_MANPOWER = "soviet_manpower"
WEATHER_STAGES = ("first_snow", "second_snow", "spring_clear", "winter_restore")
MANPOWER_CREDITS = {
    "Point of Interest": Fraction(1, 100), "Small Town": Fraction(1, 10),
    "Large Town": Fraction(1, 2), "Small City": 1, "Major City": 3, "Great City": 3,
    "Partisan": Fraction(1, 4),
}


def manpower_credit(kind, roll=None):
    if kind == "KZ or EZ":
        if type(roll) is not int or not 1 <= roll <= 10:
            raise ValueError("A KZ or EZ liberation requires a D10 result.")
        return Fraction(1, 5) if roll <= 5 else Fraction(3, 10) if roll <= 8 else Fraction(1, 2)
    if roll is not None or kind not in MANPOWER_CREDITS:
        raise ValueError("Choose an eligible habitation or partisan band.")
    return MANPOWER_CREDITS[kind]


def month_index(date):
    return date[0] * 12 + date[1] - 1


@dataclass(frozen=True)
class FoodEffects:
    deficient: int = 0
    relief: int = 0
    famine: bool = False
    pp_debits: int = 0
    control_turns: int = 0

    @property
    def cev_factor(self):
        if not self.famine:
            return Fraction(1)
        return Fraction(7, 8) if self.relief >= 3 else Fraction(3, 4)

    def acev(self, printed):
        if not self.famine:
            return printed
        return 0 if self.relief >= 3 else -1

    def nem(self, printed):
        return min(-1, printed - 1) if self.famine else printed


class SovietRecoveryLedger:
    def __init__(self, entries):
        self.weather, self.control, self.imports = {}, {}, {}
        for entry in entries:
            if entry["kind"] == SOVIET_RECOVERY:
                self.apply(entry["payload"])

    def apply(self, row):
        operation, turn = row["operation"], row["window"][0]
        if operation == "food_control":
            if turn in self.control:
                raise ValueError("Food-area control was already reviewed this Game Turn.")
            self.control[turn] = row
        elif operation == "food_import":
            deliveries = self.imports.setdefault(turn, {})
            reference = row["receipt"].strip().casefold()
            if reference in deliveries:
                raise ValueError("This food shipment is already recorded for the Game Turn.")
            deliveries[reference] = to_fraction(row["nsp"])
        else:
            if operation in self.weather:
                raise ValueError("This Soviet weather milestone was already recorded.")
            first, second = (self.weather.get(stage) for stage in WEATHER_STAGES[:2])
            if operation == "second_snow" and (first is None or turn <= first["window"][0] or "spring_clear" in self.weather):
                raise ValueError("Record the first Moscow snow on an earlier Game Turn.")
            if operation == "spring_clear" and (
                first is None or turn <= (second or first)["window"][0] or row["date"][0] < 1942
            ):
                raise ValueError("Record the first winter's Moscow snow before the spring clearing.")
            if operation == "winter_restore" and ("spring_clear" not in self.weather
                                                    or turn < self.weather["spring_clear"]["window"][0]):
                raise ValueError("The winter restoration follows the first post-winter Kharkov clearing.")
            self.weather[operation] = row

    def baseline_cev(self, game_turn, guided_campaign=False):
        active = {name for name, row in self.weather.items() if row["window"][0] <= game_turn}
        if "winter_restore" in active:
            return Fraction(1)
        if "spring_clear" in active:
            return Fraction(3, 4)
        if "second_snow" in active and self.weather["second_snow"]["soviet_initiative"]:
            return Fraction(1)
        return Fraction(3, 4) if guided_campaign or active else Fraction(1)

    def food_effects(self, game_turn):
        first_loss = next((row for _, row in sorted(self.control.items()) if row["enemy_held"]), None)
        if first_loss is None:
            return FoodEffects()
        first_turn = first_loss["window"][0]
        first_date = first_loss["date"]
        first_half = int(first_date[2] == "II")
        deficient = relief = own_turns = 0
        famine = False
        enemy_held = True
        debit_months = set()
        for turn in range(first_turn, game_turn + 1):
            if famine and relief < 3:
                debit_months.add(month_index(first_date) + (first_half + turn - first_turn) // 2)
            if turn == game_turn:
                break
            if turn in self.control:
                enemy_held = self.control[turn]["enemy_held"]
            own_turns = 0 if enemy_held else own_turns + 1
            adequate = own_turns >= 24 or sum(self.imports.get(turn, {}).values()) >= 50
            if adequate:
                deficient = 0
                if famine:
                    relief += 1
                    if relief == 6:
                        famine = False
            else:
                deficient += 1
                relief = 0
                famine = famine or deficient >= 3
        return FoodEffects(deficient, relief, famine, len(debit_months), own_turns)
