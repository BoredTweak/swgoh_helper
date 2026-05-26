"""Discord-independent helpers for ROTE command argument handling."""

from typing import Optional

from swgoh_helper.models import VALID_ROTE_OUTPUT_FORMATS

DISCORD_ROTE_OUTPUT_FORMATS = tuple(
    output_format
    for output_format in VALID_ROTE_OUTPUT_FORMATS
    if output_format != "limited"
)


def _parse_planet_identifiers(planets: Optional[str]) -> list[str]:
    """Parse and normalize planet identifiers from Discord command input."""
    if not planets:
        return []

    identifiers = [
        token.strip().upper()
        for token in planets.replace(";", ",").replace(" ", ",").split(",")
        if token.strip()
    ]

    if len(identifiers) > 3:
        raise ValueError("--planets accepts at most 3 identifiers.")

    return identifiers


def parse_planet_identifiers(planets: Optional[str]) -> list[str]:
    """Public alias for parser helper used by the ROTE cog."""
    return _parse_planet_identifiers(planets)
