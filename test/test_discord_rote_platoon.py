"""Tests for Discord rote-platoon argument handling."""

import pytest

from swgoh_discord.cogs.rote_helpers import (
    DISCORD_ROTE_OUTPUT_FORMATS,
    _parse_planet_identifiers,
)


def test_discord_output_formats_include_planets_but_not_limited() -> None:
    """Discord command should allow planets output but keep limited disabled."""
    assert "planets" in DISCORD_ROTE_OUTPUT_FORMATS
    assert "limited" not in DISCORD_ROTE_OUTPUT_FORMATS


@pytest.mark.parametrize(
    "planets,expected",
    [
        ("DS1,N1,LS1", ["DS1", "N1", "LS1"]),
        ("ds1 n1 ls1", ["DS1", "N1", "LS1"]),
        ("ls3b", ["LS3B"]),
        (None, []),
        ("", []),
    ],
)
def test_parse_planet_identifiers_normalizes_values(
    planets: str | None, expected: list[str]
) -> None:
    """Parser should normalize separators and letter case like the CLI path."""
    assert _parse_planet_identifiers(planets) == expected


def test_parse_planet_identifiers_rejects_more_than_three() -> None:
    """Discord command should enforce the same 3-planet limit as CLI."""
    with pytest.raises(ValueError, match="at most 3"):
        _parse_planet_identifiers("DS1,N1,LS1,DS2")
