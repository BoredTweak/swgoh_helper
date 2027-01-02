"""Tests for ROTE platoon operation optimization and reporting."""

from swgoh_helper.models import (
    CoverageMatrix,
    PlayerUnitInfo,
    RotePath,
    RotePlatoonRosterData,
    TerritoryPlatoonData,
    UnitCoverage,
)
from swgoh_helper.analysis.rote.platoon_optimizer import (
    RotePlatoonOptimizer,
    format_operations_report,
)


def _make_matrix() -> CoverageMatrix:
    unit_a = UnitCoverage(
        unit_id="UNIT_A",
        unit_name="Unit A",
        alignment=2,
        combat_type=1,
        categories=[],
        players_by_relic={
            5: [
                PlayerUnitInfo(player_name="Alice", ally_code=1, relic_tier=5),
                PlayerUnitInfo(player_name="Bob", ally_code=2, relic_tier=5),
                PlayerUnitInfo(player_name="Cara", ally_code=3, relic_tier=5),
            ]
        },
    )
    unit_b = UnitCoverage(
        unit_id="UNIT_B",
        unit_name="Unit B",
        alignment=2,
        combat_type=1,
        categories=[],
        players_by_relic={
            5: [
                PlayerUnitInfo(player_name="Dane", ally_code=4, relic_tier=5),
                PlayerUnitInfo(player_name="Eli", ally_code=5, relic_tier=5),
                PlayerUnitInfo(player_name="Finn", ally_code=6, relic_tier=5),
                PlayerUnitInfo(player_name="Gia", ally_code=7, relic_tier=5),
            ]
        },
    )

    return CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild_1",
        member_count=7,
        units={"UNIT_A": unit_a, "UNIT_B": unit_b},
    )


def _make_roster_data() -> RotePlatoonRosterData:
    territory = TerritoryPlatoonData(
        planet_id="ds_test",
        territory="Test Planet",
        path=RotePath.DARK_SIDE,
        phase=1,
        is_bonus=False,
        min_relic=5,
        operation_effect="Test",
        gp_per_operation=10_000_000,
        gp_thresholds={"1": 100_000_000},
        platoon_roster={
            "1": ["UNIT_A", "UNIT_A", "UNIT_B"],
        },
    )
    return RotePlatoonRosterData(
        version="1.1",
        last_updated="2026-05-01",
        notes="",
        territories=[territory],
    )


def test_low_buffer_units_include_deployable_players():
    optimizer = RotePlatoonOptimizer(_make_matrix(), _make_roster_data())

    territory = optimizer.analyze_all()[0]
    operation = territory.operations[0]

    assert operation.is_completable is True
    assert len(operation.low_buffer_units) == 1

    low_buffer_unit = operation.low_buffer_units[0]
    assert low_buffer_unit.unit_name == "Unit A"
    assert low_buffer_unit.buffer == 1
    assert low_buffer_unit.deployable_players == ["Alice", "Bob", "Cara"]


def test_report_calls_out_tight_buffer_and_deployers():
    optimizer = RotePlatoonOptimizer(_make_matrix(), _make_roster_data())
    analyses = optimizer.analyze_all()

    report = format_operations_report(
        guild_name="Test Guild",
        member_count=7,
        analyses=analyses,
    )

    assert "Tight buffer" in report
    assert "Unit A (3/2, buffer +1)" in report
    assert "Deployers: Alice, Bob, Cara" in report


def test_ships_use_7_star_threshold_in_high_relic_territories():
    ship_coverage = UnitCoverage(
        unit_id="SHIP_A",
        unit_name="Ship A",
        alignment=2,
        combat_type=2,
        categories=[],
        players_by_relic={
            7: [
                PlayerUnitInfo(player_name="Pilot", ally_code=8, relic_tier=7),
            ]
        },
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild_1",
        member_count=1,
        units={"SHIP_A": ship_coverage},
    )
    territory = TerritoryPlatoonData(
        planet_id="ds_phase4",
        territory="Haven-class Medical Station",
        path=RotePath.DARK_SIDE,
        phase=4,
        is_bonus=False,
        min_relic=8,
        operation_effect="Test",
        gp_per_operation=18_000_000,
        gp_thresholds={"1": 100_000_000},
        platoon_roster={"1": ["SHIP_A"]},
    )
    roster_data = RotePlatoonRosterData(
        version="1.1",
        last_updated="2026-05-17",
        notes="",
        territories=[territory],
    )

    optimizer = RotePlatoonOptimizer(matrix, roster_data)
    analysis = optimizer.analyze_all()[0].operations[0]

    assert analysis.is_completable is True
    assert analysis.unfillable_slots == 0
