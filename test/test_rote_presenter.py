"""Tests for ROTE presenter owner output."""

from swgoh_helper.models import CombatType
from swgoh_helper.models.rote import (
    CoverageMatrix,
    PersonalFarmRecommendation,
    PersonalFarmReport,
    PlayerUnitInfo,
    RotePath,
    SimpleRoteRequirements,
    UnitType,
    UnitCoverage,
    UnitRequirement,
)
from swgoh_helper.analysis.rote.bottleneck_analyzer import BottleneckAnalyzer
from swgoh_helper.analysis.rote.coverage import CoverageAnalyzer
from swgoh_helper.analysis.rote.gap_analyzer import GapAnalyzer
from swgoh_helper.presentation.rote_presenter import RotePresenter
from swgoh_helper.analysis.rote.roundup_analyzer import (
    RoundupAggregateRequirement,
    RoundupBlockingUnit,
    RoundupLimitedUnit,
    RoundupOperationStatus,
    RoundupPlanetStatus,
    RoundupReport,
)


def test_output_format_owners_groups_requirements_by_territory():
    """Presenter should list qualifying owners under each territory."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=2,
            ),
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=3,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=8,
                        ),
                    ]
                },
            ),
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={5: []},
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="owners",
    )

    assert "**Requirement Owners**" in output
    assert "DS1 Mustafar:" in output
    assert "- Darth Vader R7 x2: Alpha, Beta" in output
    assert "- Grand Admiral Thrawn R5: (none)" in output


def test_output_format_gaps_only_shows_gap_sections():
    """Presenter should support rendering only gap-related sections."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=2,
            )
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=1,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={7: []},
            )
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="gaps",
    )

    assert "**Gaps**" in output
    assert "**Coverage**" not in output


def test_output_format_coverage_only_shows_coverage_section():
    """Presenter should support rendering only coverage sections."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=2,
            )
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=1,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={7: []},
            )
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="coverage",
    )

    assert "**Coverage**" in output
    assert "**Gaps**" not in output


def test_output_format_gaps_includes_noncritical_unfillable_gaps():
    """Gaps view should include unfillable warning gaps, not just critical gaps."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="MTALZIN",
                unit_name="Mother Talzin",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Dathomir",
                count=5,
            )
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=10,
        units={
            "MTALZIN": UnitCoverage(
                unit_id="MTALZIN",
                unit_name="Mother Talzin",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Gamma",
                            ally_code=333333333,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Delta",
                            ally_code=444444444,
                            relic_tier=7,
                        ),
                    ]
                },
            )
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="gaps",
    )

    assert "DS3 Dathomir:" in output
    assert "- Mother Talzin R7: 4/5 (Alpha, Beta, Gamma, Delta)" in output


def test_output_format_mine_groups_requester_coverage_by_territory():
    """Mine view should show requirements requester can cover grouped by territory."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Coruscant",
                count=1,
            ),
            UnitRequirement(
                unit_id="EPALPATINE",
                unit_name="Emperor Palpatine",
                min_relic=6,
                path=RotePath.DARK_SIDE,
                territory="Coruscant",
                count=1,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=3,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        )
                    ]
                },
            ),
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=6,
                        ),
                    ]
                },
            ),
            "TARKIN": UnitCoverage(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Gamma",
                            ally_code=333333333,
                            relic_tier=5,
                        )
                    ]
                },
            ),
            "EPALPATINE": UnitCoverage(
                unit_id="EPALPATINE",
                unit_name="Emperor Palpatine",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    6: [
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=6,
                        )
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="mine",
        requester_ally_code=111111111,
    )

    assert "**Your Planet Coverage**" in output
    assert "DS1 Mustafar:" in output
    assert "You own **2/2** at the required levels." in output
    assert "- Darth Vader R7" in output
    assert "- Grand Admiral Thrawn R5" in output
    assert "- Grand Moff Tarkin R5" not in output
    assert "- Emperor Palpatine R6" not in output


def test_output_format_mine_shows_success_when_no_qualifying_requirements():
    """Mine view should report when requester cannot cover any requirements."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            )
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=2,
        units={
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=5,
                        ),
                    ]
                },
            )
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="mine",
        requester_ally_code=333333333,
    )

    assert "You do not currently qualify for any platoon requirements." in output


def test_output_format_mine_adds_limited_availability_callout():
    """Mine view should call out units with low owner counts."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="MILLENNIUMFALCON",
                unit_name="Millennium Falcon",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
                unit_type=UnitType.SHIP,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=6,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Gamma",
                            ally_code=333333333,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Delta",
                            ally_code=444444444,
                            relic_tier=7,
                        ),
                    ]
                },
            ),
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Gamma",
                            ally_code=333333333,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Delta",
                            ally_code=444444444,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Epsilon",
                            ally_code=555555555,
                            relic_tier=5,
                        ),
                    ]
                },
            ),
            "TARKIN": UnitCoverage(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        )
                    ]
                },
            ),
            "MILLENNIUMFALCON": UnitCoverage(
                unit_id="MILLENNIUMFALCON",
                unit_name="Millennium Falcon",
                alignment=2,
                combat_type=CombatType.SHIP,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                            rarity=7,
                        )
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="mine",
        requester_ally_code=111111111,
    )

    assert (
        "You own **3/3** characters and **1/1** ships at the required levels." in output
    )
    assert "- Darth Vader R7 **You are one of only" not in output
    assert (
        "- Grand Moff Tarkin R5 "
        "**PRIORITY DEPLOY: You are the only player that owns this unit at the required level**"
        in output
    )
    assert (
        "- Millennium Falcon 7* **PRIORITY DEPLOY: You are the only player that owns this unit"
        in output
    )
    assert "- Grand Admiral Thrawn R5 **You are one of only" not in output


def test_output_format_limited_counts_unique_character_requirements_per_member():
    """Limited view should list each member with unique limited character counts."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=5,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=4,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=7,
                        ),
                    ]
                },
            ),
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        )
                    ]
                },
            ),
            "TARKIN": UnitCoverage(
                unit_id="TARKIN",
                unit_name="Grand Moff Tarkin",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Charlie",
                            ally_code=333333333,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Delta",
                            ally_code=444444444,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        ),
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="limited",
    )

    assert "**Limited Availability by Member**" in output
    assert "- Alpha: 3 limited availability characters" in output
    assert "- Beta: 2 limited availability characters" in output
    assert "- Charlie: 1 limited availability character" in output
    assert "- Delta: 1 limited availability character" in output


def test_output_format_mine_sorts_scarcest_units_first_within_territory():
    """Mine view should sort sole-owner and scarcer units first for deploy priority."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="A",
                unit_name="Unit A",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="B",
                unit_name="Unit B",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="C",
                unit_name="Unit C",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=5,
        units={
            "A": UnitCoverage(
                unit_id="A",
                unit_name="Unit A",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha", ally_code=111111111, relic_tier=7
                        )
                    ]
                },
            ),
            "B": UnitCoverage(
                unit_id="B",
                unit_name="Unit B",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha", ally_code=111111111, relic_tier=7
                        ),
                        PlayerUnitInfo(
                            player_name="Beta", ally_code=222222222, relic_tier=7
                        ),
                    ]
                },
            ),
            "C": UnitCoverage(
                unit_id="C",
                unit_name="Unit C",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha", ally_code=111111111, relic_tier=7
                        ),
                        PlayerUnitInfo(
                            player_name="Beta", ally_code=222222222, relic_tier=7
                        ),
                        PlayerUnitInfo(
                            player_name="Gamma", ally_code=333333333, relic_tier=7
                        ),
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="mine",
        requester_ally_code=111111111,
    )

    idx_a = output.index("- Unit A R7")
    idx_b = output.index("- Unit B R7")
    idx_c = output.index("- Unit C R7")
    assert idx_a < idx_b < idx_c


def test_output_format_mine_uses_unique_character_requirements_per_planet():
    """Mine ratio should count unique character requirements per planet."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=2,
            ),
            UnitRequirement(
                unit_id="VADER",
                unit_name="Darth Vader",
                min_relic=8,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
            UnitRequirement(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=2,
        units={
            "VADER": UnitCoverage(
                unit_id="VADER",
                unit_name="Darth Vader",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    8: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=8,
                        )
                    ]
                },
            ),
            "THRAWN": UnitCoverage(
                unit_id="THRAWN",
                unit_name="Grand Admiral Thrawn",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        )
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="mine",
        requester_ally_code=111111111,
    )

    assert "You own **2/2** at the required levels." in output


def test_output_format_planets_lists_unit_counts_by_planet():
    """Planets view should show per-planet unit totals."""
    requirements = SimpleRoteRequirements(
        last_updated="2026-04-01",
        requirements=[
            UnitRequirement(
                unit_id="JEDIKNIGHTREVAN",
                unit_name="Jedi Knight Revan",
                min_relic=5,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=2,
            ),
            UnitRequirement(
                unit_id="JEDIKNIGHTREVAN",
                unit_name="Jedi Knight Revan",
                min_relic=5,
                path=RotePath.LIGHT_SIDE,
                territory="Coruscant",
                count=1,
            ),
            UnitRequirement(
                unit_id="JEDIKNIGHTREVAN",
                unit_name="Jedi Knight Revan",
                min_relic=5,
                path=RotePath.NEUTRAL,
                territory="Corellia",
                count=1,
            ),
            UnitRequirement(
                unit_id="CAPITALCHIMAERA",
                unit_name="Chimaera",
                min_relic=7,
                path=RotePath.DARK_SIDE,
                territory="Mustafar",
                count=1,
                unit_type=UnitType.SHIP,
            ),
        ],
    )
    matrix = CoverageMatrix(
        guild_name="Test Guild",
        guild_id="guild-1",
        member_count=3,
        units={
            "JEDIKNIGHTREVAN": UnitCoverage(
                unit_id="JEDIKNIGHTREVAN",
                unit_name="Jedi Knight Revan",
                alignment=2,
                combat_type=CombatType.CHARACTER,
                players_by_relic={
                    5: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=5,
                        ),
                        PlayerUnitInfo(
                            player_name="Beta",
                            ally_code=222222222,
                            relic_tier=6,
                        ),
                    ]
                },
            ),
            "CAPITALCHIMAERA": UnitCoverage(
                unit_id="CAPITALCHIMAERA",
                unit_name="Chimaera",
                alignment=2,
                combat_type=CombatType.SHIP,
                players_by_relic={
                    7: [
                        PlayerUnitInfo(
                            player_name="Alpha",
                            ally_code=111111111,
                            relic_tier=7,
                        )
                    ]
                },
            ),
        },
    )
    analyzer = CoverageAnalyzer(matrix, requirements)
    gap_analyzer = GapAnalyzer(matrix, requirements)
    bottleneck_analyzer = BottleneckAnalyzer(matrix, requirements)

    output = RotePresenter().format_results(
        analyzer,
        matrix,
        gap_analyzer,
        bottleneck_analyzer,
        output_format="planets",
    )

    assert "**Planet Requirements**" in output
    assert "DS1 Mustafar:" in output
    assert "LS1 Coruscant:" in output
    assert "N1 Corellia:" in output
    assert "- Jedi Knight Revan R5: need 2, guild has 2" in output
    assert "- Jedi Knight Revan R5: need 1, guild has 2" in output
    assert "- Chimaera 7*: need 1, guild has 1" in output


def test_planets_roundup_calls_out_cross_planet_contention_for_shared_shortfall():
    """Roundup output should explain simultaneous shortfalls even when planets look complete in isolation."""
    report = RoundupReport(
        selected_planets=["DS2", "N2", "LS2"],
        planet_statuses=[
            RoundupPlanetStatus(
                territory="Geonosis",
                path="dark_side",
                phase=2,
                is_bonus=False,
                min_relic=6,
                operations=[
                    RoundupOperationStatus(
                        territory="Geonosis",
                        operation_num=1,
                        total_slots=15,
                        fillable_slots=15,
                    )
                ],
            )
        ],
        aggregated_requirements=[
            RoundupAggregateRequirement(
                unit_id="BOBAFETTSCION",
                unit_name="Boba Fett, Scion of Jango",
                min_relic=6,
                is_ship=False,
                needed=12,
                available=10,
                territories=["Geonosis", "Felucia", "Bracca"],
                deployable_players=["Player A", "Player B"],
            )
        ],
    )

    output = RotePresenter().format_planets_roundup(report, "Test Guild", 50)

    assert "❌ Boba Fett, Scion of Jango: R6+: need 12, 10 available" in output


def test_planets_roundup_marks_limited_requirements_with_warning_status():
    """Combined roundup requirements should use warning status for limited availability."""
    report = RoundupReport(
        selected_planets=["DS2"],
        planet_statuses=[],
        aggregated_requirements=[
            RoundupAggregateRequirement(
                unit_id="LIMITED_UNIT",
                unit_name="Limited Unit",
                min_relic=6,
                is_ship=False,
                needed=2,
                available=3,
                territories=["Geonosis"],
                deployable_players=["Player A", "Player B", "Player C"],
            ),
            RoundupAggregateRequirement(
                unit_id="HEALTHY_UNIT",
                unit_name="Healthy Unit",
                min_relic=6,
                is_ship=False,
                needed=2,
                available=5,
                territories=["Geonosis"],
                deployable_players=[
                    "Player A",
                    "Player B",
                    "Player C",
                    "Player D",
                    "Player E",
                ],
            ),
        ],
    )

    output = RotePresenter().format_planets_roundup(report, "Test Guild", 50)

    assert "⚠️ Limited Unit: R6+: need 2, 3 available" in output
    assert "✅ Healthy Unit: R6+: need 2, 5 available" in output


def test_planets_roundup_groups_same_unit_across_multiple_relic_tiers():
    """Combined roundup output should list each unit once with tier breakdown details."""
    report = RoundupReport(
        selected_planets=["DS2", "N3"],
        planet_statuses=[],
        aggregated_requirements=[
            RoundupAggregateRequirement(
                unit_id="BOBAFETTSCION",
                unit_name="Boba Fett, Scion of Jango",
                min_relic=6,
                is_ship=False,
                needed=7,
                available=12,
                shared_available=6,
                territories=["Geonosis"],
                deployable_players=[],
            ),
            RoundupAggregateRequirement(
                unit_id="BOBAFETTSCION",
                unit_name="Boba Fett, Scion of Jango",
                min_relic=7,
                is_ship=False,
                needed=6,
                available=9,
                shared_available=9,
                territories=["Tatooine"],
                deployable_players=[],
            ),
        ],
    )

    output = RotePresenter().format_planets_roundup(report, "Test Guild", 50)

    assert (
        "❌ Boba Fett, Scion of Jango: R7+: need 6, 9 available; "
        "R6+: need 7, 12 total (6 allocatable after higher tiers)"
    ) in output
    assert output.count("Boba Fett, Scion of Jango") == 1


def test_planets_roundup_marks_operation_limited_units_as_warning():
    """Combined roundup should surface warning when operations flag a unit as limited."""
    report = RoundupReport(
        selected_planets=["DS2"],
        planet_statuses=[
            RoundupPlanetStatus(
                territory="Geonosis",
                path="dark_side",
                phase=2,
                is_bonus=False,
                min_relic=6,
                operations=[
                    RoundupOperationStatus(
                        territory="Geonosis",
                        operation_num=5,
                        total_slots=15,
                        fillable_slots=15,
                        limited_units=[
                            RoundupLimitedUnit(
                                unit_name="B2 Super Battle Droid",
                                needed=1,
                                available=3,
                                deployable_players=["Player A", "Player B", "Player C"],
                            )
                        ],
                    )
                ],
            )
        ],
        aggregated_requirements=[
            RoundupAggregateRequirement(
                unit_id="B2SUPERBATTLEDROID",
                unit_name="B2 Super Battle Droid",
                min_relic=6,
                is_ship=False,
                needed=2,
                available=4,
                shared_available=4,
                territories=["Geonosis"],
                deployable_players=["Player A", "Player B", "Player C", "Player D"],
            )
        ],
    )

    output = RotePresenter().format_planets_roundup(report, "Test Guild", 50)

    assert "⚠️ B2 Super Battle Droid: R6+: need 2, 4 available" in output


def test_planets_roundup_template_renders_ship_thresholds_and_operation_details():
    report = RoundupReport(
        selected_planets=["DS4"],
        planet_statuses=[
            RoundupPlanetStatus(
                territory="Haven-class Medical Station",
                path="dark_side",
                phase=4,
                is_bonus=False,
                min_relic=8,
                operations=[
                    RoundupOperationStatus(
                        territory="Haven-class Medical Station",
                        operation_num=4,
                        total_slots=15,
                        fillable_slots=13,
                        blocking_units=[
                            RoundupBlockingUnit(
                                unit_name="Director Krennic",
                                needed=1,
                                available=0,
                            )
                        ],
                        limited_units=[
                            RoundupLimitedUnit(
                                unit_name="Darth Vader",
                                needed=1,
                                available=3,
                                deployable_players=[
                                    "Player A",
                                    "Player B",
                                    "Player C",
                                    "Player D",
                                ],
                            )
                        ],
                    )
                ],
            )
        ],
        aggregated_requirements=[
            RoundupAggregateRequirement(
                unit_id="TEST_SHIP",
                unit_name="Test Ship",
                min_relic=8,
                is_ship=True,
                needed=2,
                available=1,
            )
        ],
    )

    output = RotePresenter().format_planets_roundup(report, "Test Guild", 50)

    assert "❌ Test Ship: 8*+: need 2, 1 available" in output
    assert "**DS4 Haven-class Medical Station** (R8)" in output
    assert "⚠️ 0/1 operations completable" in output
    assert "  ❌ Op 4: 13/15 slots" in output
    assert "     ❌ Director Krennic: need 1, have 0 (short 1)" in output
    assert (
        "     ⚠️ Darth Vader: limited (buffer 2, players: "
        "Player A, Player B, Player C (+1))"
    ) in output


def test_personal_farm_report_template_renders_recommendations_and_qualified_units():
    report = PersonalFarmReport(
        player_name="Alpha",
        ally_code=111111111,
        guild_name="Test Guild",
        guild_member_count=20,
        max_phase="3",
        total_gaps=4,
        units_player_can_help=1,
        units_player_already_qualifies=11,
        recommendations=[
            PersonalFarmRecommendation(
                unit_id="VADER",
                unit_name="Darth Vader",
                required_relic=7,
                territories=["Mustafar"],
                current_relic=5,
                gear_level=13,
                rarity=7,
                has_unit=True,
                relic_gap=2,
                gear_gap=0,
                star_gap=0,
                distance_score=0.5,
                guild_owners=1,
                slots_needed=2,
                slots_unfillable=1,
                guild_density=0.5,
                need_score=1.0,
                priority_score=1.0,
                priority_rank=1,
            )
        ],
        already_qualified=[f"Unit {i:02}" for i in range(11)],
    )

    output = RotePresenter().format_personal_farm_report(report)

    assert "**Farm Recommendations for Alpha**" in output
    assert "Tiers: 1-3" in output
    assert "🔴 **Darth Vader** → R7" in output
    assert "❌ 1/2 (1 unfilled)" in output
    assert "Unit 00, Unit 01" in output
    assert "(+1 more)" in output


def test_personal_farm_report_template_handles_empty_recommendations():
    report = PersonalFarmReport(
        player_name="Alpha",
        ally_code=111111111,
        guild_name="Test Guild",
        guild_member_count=20,
        total_gaps=0,
        units_player_can_help=0,
        units_player_already_qualifies=0,
        recommendations=[],
        already_qualified=["Darth Vader"],
    )

    output = RotePresenter().format_personal_farm_report(report)

    assert "✅ No farming recommendations - you already cover all guild needs!" in output
    assert "**Already Qualified**" not in output
