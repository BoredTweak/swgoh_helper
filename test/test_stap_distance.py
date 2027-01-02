"""Tests for guild STAP level reporting."""

from types import SimpleNamespace
from unittest.mock import Mock

import swgoh_helper.app as app_module
from swgoh_helper.analysis.stap_distance import GuildStapDistanceApp


def _member(name: str, ally_code: int | None):
    return SimpleNamespace(player_name=name, ally_code=ally_code)


def _roster(ally_code: int, relic_tier: int | None = None):
    units = []
    if relic_tier is not None:
        unit_data = SimpleNamespace(
            base_id="STAP",
            relic_tier_or_minus_one=relic_tier,
            gear_level=13,
            rarity=7,
        )
        units.append(SimpleNamespace(data=unit_data))
    return SimpleNamespace(
        data=SimpleNamespace(ally_code=ally_code),
        units=units,
    )


def test_analyze_guild_sorts_members_by_r10_distance_without_rendering_it():
    members = [
        _member("R9 Player", 101),
        _member("R10 Player", 102),
        _member("No STAP", 103),
        _member("Unavailable Roster", 104),
        _member("No Ally Code", None),
    ]
    service = Mock()
    service.get_guild_from_ally_code.return_value = (
        "guild-1",
        "Test Guild",
        [101, 102, 103, 104],
    )
    service.get_guild.return_value = SimpleNamespace(
        data=SimpleNamespace(members=members)
    )
    service.get_guild_rosters.return_value = [
        _roster(101, relic_tier=9),
        _roster(102, relic_tier=10),
        _roster(103),
    ]
    app = GuildStapDistanceApp("unused", data_service=service)

    output = app.analyze_guild("102")

    assert "Guild: Test Guild" in output
    assert "R10 Player" in output
    assert "R9 Player" in output
    assert "No STAP" in output
    assert "Unavailable Roster" in output
    assert "No Ally Code" in output
    assert output.index("R10 Player") < output.index("R9 Player")
    assert "Player" in output.splitlines()[1]
    assert "STAP" in output.splitlines()[1]
    assert "101" not in output
    assert "102" not in output
    assert "0.0" not in output
    assert "Unavailable" in output
    service.get_guild_rosters.assert_called_once_with(
        [101, 102, 103, 104], delay_seconds=1.0
    )


def test_stap_distance_cli_uses_player_ally_code(monkeypatch, capsys):
    app = Mock()
    app.analyze_guild.return_value = "Guild distance report"
    monkeypatch.setattr(app_module, "SWGOH_API_KEY", "test-key")
    monkeypatch.setattr(app_module, "build_stap_distance_app", Mock(return_value=app))
    monkeypatch.setattr(app_module.sys, "argv", ["stap-distance", "968379237"])

    app_module.run_stap_distance()

    app.analyze_guild.assert_called_once_with("968379237")
    assert capsys.readouterr().out.strip() == "Guild distance report"
