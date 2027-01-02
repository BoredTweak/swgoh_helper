"""Tests for shared-pool assignment behavior in the planets roundup analyzer."""

from swgoh_helper.models import CombatType
from swgoh_helper.models.rote import (
    CoverageMatrix,
    PlayerUnitInfo,
    RotePath,
    RotePlatoonRosterData,
    SimpleRoteRequirements,
    TerritoryPlatoonData,
    UnitCoverage,
)
from swgoh_helper.analysis.rote.roundup_analyzer import RoundupAnalyzer


def _make_single_unit_matrix(owner_count: int) -> CoverageMatrix:
    owners = [
        PlayerUnitInfo(
            player_name=f"Player {idx}",
            ally_code=idx,
            relic_tier=6,
        )
        for idx in range(1, owner_count + 1)
    ]
    return CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=owner_count,
        units={
            "UNIT_A": UnitCoverage(
                unit_id="UNIT_A",
                unit_name="Unit A",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                categories=[],
                players_by_relic={6: owners},
            )
        },
    )


def _make_requirements() -> SimpleRoteRequirements:
    return SimpleRoteRequirements(last_updated="2026-05-19", requirements=[])


def test_planet_analysis_uses_one_shared_pool_across_selected_planets():
    matrix = _make_single_unit_matrix(owner_count=2)
    roster_data = RotePlatoonRosterData(
        version="1.1",
        last_updated="2026-05-19",
        territories=[
            TerritoryPlatoonData(
                planet_id="ds_geonosis",
                territory="Geonosis",
                path=RotePath.DARK_SIDE,
                phase=2,
                is_bonus=False,
                min_relic=6,
                operation_effect="Test",
                gp_per_operation=11_000_000,
                gp_thresholds={"1": 100_000_000},
                platoon_roster={"1": ["UNIT_A", "UNIT_A"]},
            ),
            TerritoryPlatoonData(
                planet_id="mid_felucia",
                territory="Felucia",
                path=RotePath.NEUTRAL,
                phase=2,
                is_bonus=False,
                min_relic=6,
                operation_effect="Test",
                gp_per_operation=11_000_000,
                gp_thresholds={"1": 100_000_000},
                platoon_roster={"1": ["UNIT_A", "UNIT_A"]},
            ),
        ],
    )

    report = RoundupAnalyzer(matrix, _make_requirements(), roster_data).analyze_planets(
        ["DS2", "N2"]
    )

    geonosis_op = report.planet_statuses[0].operations[0]
    felucia_op = report.planet_statuses[1].operations[0]

    assert geonosis_op.fillable_slots == 2
    assert geonosis_op.is_complete is True
    assert felucia_op.fillable_slots == 0
    assert felucia_op.is_complete is False
    assert felucia_op.blocking_units[0].unit_name == "Unit A"
    assert felucia_op.blocking_units[0].needed == 2
    assert felucia_op.blocking_units[0].available == 0


def test_planet_analysis_consumes_assignments_between_operations():
    matrix = _make_single_unit_matrix(owner_count=1)
    roster_data = RotePlatoonRosterData(
        version="1.1",
        last_updated="2026-05-19",
        territories=[
            TerritoryPlatoonData(
                planet_id="ds_geonosis",
                territory="Geonosis",
                path=RotePath.DARK_SIDE,
                phase=2,
                is_bonus=False,
                min_relic=6,
                operation_effect="Test",
                gp_per_operation=11_000_000,
                gp_thresholds={"1": 100_000_000},
                platoon_roster={"1": ["UNIT_A"], "2": ["UNIT_A"]},
            )
        ],
    )

    report = RoundupAnalyzer(matrix, _make_requirements(), roster_data).analyze_planets(
        ["DS2"]
    )

    first_op = report.planet_statuses[0].operations[0]
    second_op = report.planet_statuses[0].operations[1]

    assert first_op.fillable_slots == 1
    assert first_op.is_complete is True
    assert second_op.fillable_slots == 0
    assert second_op.is_complete is False
    assert second_op.blocking_units[0].available == 0


def test_planet_analysis_shared_pool_counts_overlapping_relic_tiers_once():
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=2,
        units={
            "UNIT_A": UnitCoverage(
                unit_id="UNIT_A",
                unit_name="Unit A",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                categories=[],
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Player High",
                            ally_code=1,
                            relic_tier=7,
                        )
                    ],
                    6: [
                        PlayerUnitInfo(
                            player_name="Player Low",
                            ally_code=2,
                            relic_tier=6,
                        )
                    ],
                },
            )
        },
    )
    roster_data = RotePlatoonRosterData(
        version="1.1",
        last_updated="2026-05-19",
        territories=[
            TerritoryPlatoonData(
                planet_id="ds_high",
                territory="High Tier",
                path=RotePath.DARK_SIDE,
                phase=3,
                is_bonus=False,
                min_relic=7,
                operation_effect="Test",
                gp_per_operation=11_000_000,
                gp_thresholds={"1": 100_000_000},
                platoon_roster={"1": ["UNIT_A"]},
            ),
            TerritoryPlatoonData(
                planet_id="mid_low",
                territory="Low Tier",
                path=RotePath.NEUTRAL,
                phase=2,
                is_bonus=False,
                min_relic=6,
                operation_effect="Test",
                gp_per_operation=11_000_000,
                gp_thresholds={"1": 100_000_000},
                platoon_roster={"1": ["UNIT_A", "UNIT_A"]},
            ),
        ],
    )

    report = RoundupAnalyzer(matrix, _make_requirements(), roster_data).analyze_planets(
        ["DS3", "N2"]
    )

    high_req = next(req for req in report.aggregated_requirements if req.min_relic == 7)
    low_req = next(req for req in report.aggregated_requirements if req.min_relic == 6)

    assert high_req.available == 1
    assert high_req.shared_available == 1
    assert high_req.can_fill is True
    assert low_req.available == 2
    assert low_req.shared_available == 1
    assert low_req.can_fill is False
    assert report.guild_can_complete_all is False
