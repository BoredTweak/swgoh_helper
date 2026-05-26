"""Unit tests for ROTE platoon requirements data validation."""

import json
import pytest
from pathlib import Path
from collections import defaultdict


@pytest.fixture
def rote_requirements():
    """Load the ROTE platoon requirements JSON."""
    json_path = Path("data") / "rote_platoon_requirements.json"
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_each_planet_has_90_total_units(rote_requirements):
    """Verify that each planet has exactly 90 total units/ships in platoon requirements."""
    requirements = rote_requirements["requirements"]

    # Group by path and territory, summing counts
    planet_counts: dict[tuple[str, str], int] = defaultdict(int)

    for req in requirements:
        key = (req["path"], req["territory"])
        planet_counts[key] += req["count"]

    # Check each planet has exactly 90
    errors = []
    for (path, territory), total_count in sorted(planet_counts.items()):
        if total_count != 90:
            errors.append(f"{path}/{territory}: {total_count} units (expected 90)")

    if errors:
        error_msg = "Planets with incorrect unit counts:\n" + "\n".join(errors)
        pytest.fail(error_msg)


def test_all_expected_planets_present(rote_requirements):
    """Verify all expected planets are present in the requirements."""
    requirements = rote_requirements["requirements"]

    # Extract unique path/territory combinations
    planets = {(req["path"], req["territory"]) for req in requirements}

    expected_planets = {
        # Dark Side (6 planets)
        ("dark_side", "Mustafar"),
        ("dark_side", "Geonosis"),
        ("dark_side", "Dathomir"),
        ("dark_side", "Haven-class Medical Station"),
        ("dark_side", "Malachor"),
        ("dark_side", "Death Star"),
        # Neutral (7 planets including bonus)
        ("neutral", "Corellia"),
        ("neutral", "Felucia"),
        ("neutral", "Tatooine"),
        ("neutral", "Mandalore"),
        ("neutral", "Kessel"),
        ("neutral", "Vandor"),
        ("neutral", "Hoth"),
        # Light Side (7 planets including bonus)
        ("light_side", "Coruscant"),
        ("light_side", "Bracca"),
        ("light_side", "Zeffo"),
        ("light_side", "Kashyyyk"),
        ("light_side", "Lothal"),
        ("light_side", "Ring of Kafrene"),
        ("light_side", "Scarif"),
    }

    missing = expected_planets - planets
    extra = planets - expected_planets

    errors = []
    if missing:
        errors.append(f"Missing planets: {missing}")
    if extra:
        errors.append(f"Unexpected planets: {extra}")

    if errors:
        pytest.fail("\n".join(errors))


def test_planet_count_breakdown(rote_requirements):
    """Display breakdown of unit counts per planet (informational test)."""
    requirements = rote_requirements["requirements"]

    # Group by path and territory
    planet_counts: dict[tuple[str, str], int] = defaultdict(int)

    for req in requirements:
        key = (req["path"], req["territory"])
        planet_counts[key] += req["count"]

    # Print breakdown for debugging
    print("\n\nPlanet Unit Count Breakdown:")
    print("-" * 50)

    for path in ["dark_side", "neutral", "light_side"]:
        print(f"\n{path.upper().replace('_', ' ')}:")
        path_planets = [(t, c) for (p, t), c in planet_counts.items() if p == path]
        for territory, count in sorted(path_planets):
            status = "✓" if count == 90 else f"✗ (off by {count - 90})"
            print(f"  {territory}: {count} {status}")


def test_requirements_synced_with_platoon_rosters(rote_requirements):
    """Verify that requirements field matches the actual platoon roster counts."""
    # Build a dictionary of actual counts from platoon rosters (now using unit_ids)
    # Key: (territory, path, unit_id), Value: count
    actual_counts = defaultdict(int)

    territories = rote_requirements.get("territories", [])
    for territory in territories:
        territory_name = territory.get("territory", "<unknown>")
        path = territory.get("path", "<unknown>")
        platoon_roster = territory.get("platoon_roster", {})

        # Count units across all operations in this territory
        for operation_num, unit_list in platoon_roster.items():
            for unit_id in unit_list:
                key = (territory_name, path, unit_id)
                actual_counts[key] += 1

    # Get requirements from the requirements field (using unit_id)
    requirements = rote_requirements.get("requirements", [])
    requirement_counts = {
        (req["territory"], req["path"], req["unit_id"]): req["count"]
        for req in requirements
    }

    # Compare actual vs required
    errors = []

    # Check for mismatches
    all_keys = set(actual_counts.keys()) | set(requirement_counts.keys())
    for territory, path, unit_id in sorted(all_keys):
        actual = actual_counts.get((territory, path, unit_id), 0)
        required = requirement_counts.get((territory, path, unit_id), 0)

        if actual != required:
            errors.append(
                f"{path}/{territory}/{unit_id}: "
                f"platoon_roster has {actual}, requirements has {required}"
            )

    if errors:
        error_msg = (
            "Requirements field out of sync with platoon rosters:\n" + "\n".join(errors)
        )
        pytest.fail(error_msg)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_platoon_roster_operations_have_15_units():
    """Verify each platoon_roster operation has exactly 15 units listed."""
    json_path = Path("data") / "rote_platoon_requirements.json"
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    errors = []
    for territory in data["territories"]:
        planet = territory.get("territory", "<unknown>")
        path = territory.get("path", "<unknown>")
        platoon_roster = territory.get("platoon_roster", {})
        for op, units in platoon_roster.items():
            if len(units) != 15:
                errors.append(
                    f"{path}/{planet} operation {op}: {len(units)} units (expected 15)"
                )

    if errors:
        error_msg = "Operations with incorrect unit counts:\n" + "\n".join(errors)
        pytest.fail(error_msg)
