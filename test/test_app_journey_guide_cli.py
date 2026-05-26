"""Tests for journey-guide CLI argument parsing behavior."""

import sys

import swgoh_helper.app as app_module


class _DummyJourneyGuidePathApp:
    last_call = None

    def __init__(self, api_key: str):
        self.api_key = api_key

    def analyze_player(
        self,
        ally_code: str,
        target_gl: str | None = None,
        top_n: int = 3,
        include_unowned: bool = True,
        target_kind: str | None = None,
    ) -> str:
        _DummyJourneyGuidePathApp.last_call = {
            "ally_code": ally_code,
            "target_gl": target_gl,
            "top_n": top_n,
            "include_unowned": include_unowned,
            "target_kind": target_kind,
        }
        return "ok"


def test_run_journey_guide_supports_option_ally_code(monkeypatch):
    monkeypatch.setattr(app_module, "SWGOH_API_KEY", "test-key")
    monkeypatch.setattr(
        app_module,
        "JourneyGuidePathApp",
        _DummyJourneyGuidePathApp,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "journey-guide",
            "--ally-code",
            "968-379-237",
            "--top",
            "5",
            "--owned-only",
        ],
    )

    app_module.run_journey_guide()

    assert _DummyJourneyGuidePathApp.last_call == {
        "ally_code": "968-379-237",
        "target_gl": None,
        "top_n": 5,
        "include_unowned": False,
        "target_kind": None,
    }


def test_run_journey_guide_supports_positional_ally_code(monkeypatch):
    monkeypatch.setattr(app_module, "SWGOH_API_KEY", "test-key")
    monkeypatch.setattr(
        app_module,
        "JourneyGuidePathApp",
        _DummyJourneyGuidePathApp,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "journey-guide",
            "968-379-237",
            "--target",
            "Jedi Master Kenobi",
        ],
    )

    app_module.run_journey_guide()

    assert _DummyJourneyGuidePathApp.last_call == {
        "ally_code": "968-379-237",
        "target_gl": "Jedi Master Kenobi",
        "top_n": 3,
        "include_unowned": True,
        "target_kind": None,
    }
