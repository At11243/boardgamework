"""Public entry points for independent campaign rule systems.

Dice follows v1.6a Rule 2.C.1 (printed p8 / PDF p10).
Keep UI and campaign persistence outside this package.
"""
from .dice import DiceService, ROLL_TYPES, DICE_SOURCE, dice_value, roll_dice, validate_roll
from .combat_records import attack_result_record, validate_attack_result
from .foundations import (
    DECISION_STATUSES,
    OPTIONAL_RULES_REGISTRY,
    ceil_whole,
    decision_result,
    default_rules_profile,
    floor_whole,
    format_fraction,
    parse_printed_combat_rating,
    source_locator,
    to_fraction,
    validate_rules_profile,
    validate_source_locator,
)
from .turn_sequence import (
    PHASE_END_STACKING_SUBSTEPS,
    PLAYER_TURN_SUBSTEPS,
    advance_turn_state,
    check_turn_advance_legality,
    current_substep,
    default_turn_state,
    evaluate_hex_stacking,
    non_phasing_side,
    phasing_side,
    pursuit_movement_allowance,
    turn_label,
    unit_stacking_points,
    validate_turn_state,
)
from .weather import (
    CLIMATE_ZONES,
    advance_weather_state,
    default_weather_state,
    hex_weather_status,
    lookup_sea_condition,
    lookup_temperature,
    lookup_weather_condition,
    parse_climate_zone,
    parse_climate_zone_parts,
    roll_subzone_weather,
    subzone_sea_variation,
    subzone_weather_variation,
    validate_weather_state,
)

from .movement import (
    MOVEMENT_MODES,
    classify_ground_unit_movement,
    evaluate_ground_step_cost,
    movement_allowance_for_mode,
    resolve_terrain_tec_key,
)

from .zoi import (
    evaluate_zoi_movement_cost,
    modify_zoi_across_hexside,
    unit_projected_zoi,
)

__all__ = [
    "DiceService", "ROLL_TYPES", "DICE_SOURCE", "dice_value", "roll_dice", "validate_roll",
    "attack_result_record", "validate_attack_result",
    "DECISION_STATUSES", "OPTIONAL_RULES_REGISTRY", "source_locator", "validate_source_locator",
    "default_rules_profile", "validate_rules_profile", "to_fraction", "parse_printed_combat_rating",
    "format_fraction", "floor_whole", "ceil_whole", "decision_result",
    "PLAYER_TURN_SUBSTEPS", "PHASE_END_STACKING_SUBSTEPS", "default_turn_state", "validate_turn_state",
    "advance_turn_state", "check_turn_advance_legality", "turn_label", "phasing_side", "non_phasing_side",
    "current_substep", "pursuit_movement_allowance", "unit_stacking_points", "evaluate_hex_stacking",
    "CLIMATE_ZONES", "default_weather_state", "validate_weather_state", "advance_weather_state",
    "hex_weather_status", "parse_climate_zone", "parse_climate_zone_parts",
    "lookup_temperature", "lookup_weather_condition", "lookup_sea_condition",
    "subzone_weather_variation", "subzone_sea_variation", "roll_subzone_weather",
]