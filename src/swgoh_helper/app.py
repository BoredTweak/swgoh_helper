import dotenv
import os
import sys
import traceback
import requests
from typing import Callable, Optional

from .data_access import SwgohDataService
from .progress import ProgressNotifier
from .kyrotech_analyzer import (
    KyrotechAnalyzer,
    RosterAnalyzer,
    KYROTECH_SALVAGE_IDS,
)
from .results_presenter import ResultsPresenter
from .rote_coverage import (
    build_coverage_matrix,
    filter_requirements_by_tier,
    filter_requirements_by_planet_identifiers,
    load_requirements,
    CoverageAnalyzer,
)
from .models import VALID_ROTE_OUTPUT_FORMATS
from .rote_gap_analyzer import GapAnalyzer
from .rote_bottleneck_analyzer import BottleneckAnalyzer
from .rote_presenter import RotePresenter
from .rote_bonus_readiness import BonusReadinessAnalyzer
from .journey_guide_advisor import JourneyGuideAdvisor
from .services.unit_service import UnitService
from .rote_platoon_optimizer import (
    RotePlatoonOptimizer,
    format_operations_report,
    load_platoon_roster_data,
)
from .rote_roundup_analyzer import RoundupAnalyzer
from .exceptions import AppExecutionError

dotenv.load_dotenv()

SWGOH_API_KEY = os.getenv("SWGOH_API_KEY")


class KyrotechAnalysisApp:
    """Main application orchestrator for kyrotech analysis."""

    def __init__(
        self,
        api_key: str,
        progress: Optional[ProgressNotifier] = None,
        unit_service: Optional[UnitService] = None,
        kyrotech_analyzer_factory: Optional[
            Callable[[object], KyrotechAnalyzer]
        ] = None,
        roster_analyzer_factory: Optional[
            Callable[[KyrotechAnalyzer], RosterAnalyzer]
        ] = None,
        presenter: Optional[ResultsPresenter] = None,
        data_service: Optional[SwgohDataService] = None,
    ):
        self.progress = progress or ProgressNotifier()
        self.service = data_service or SwgohDataService(api_key, progress=self.progress)
        self.presenter = presenter or ResultsPresenter()
        self.unit_service = unit_service or UnitService()
        self._kyrotech_analyzer_factory = kyrotech_analyzer_factory or KyrotechAnalyzer
        self._roster_analyzer_factory = roster_analyzer_factory or RosterAnalyzer

    def _get_unit_service(self) -> UnitService:
        service = getattr(self, "unit_service", None)
        if service is None:
            service = UnitService()
            self.unit_service = service
        return service

    def _build_roster_analyzer(self, gear_data: object) -> RosterAnalyzer:
        kyrotech_factory = getattr(
            self,
            "_kyrotech_analyzer_factory",
            KyrotechAnalyzer,
        )
        roster_factory = getattr(
            self,
            "_roster_analyzer_factory",
            RosterAnalyzer,
        )
        kyrotech_analyzer = kyrotech_factory(gear_data)
        return roster_factory(kyrotech_analyzer)

    def analyze_player(
        self,
        ally_code: str,
        include_unowned: bool = False,
        verbose: bool = False,
    ) -> str:
        """Analyze a player's roster for kyrotech requirements.

        Args:
            ally_code: Player's ally code
            include_unowned: Whether to include characters the player doesn't own
            verbose: Whether to show all characters instead of top 10
        """
        try:
            self.progress.update(
                f"Starting kyrotech analysis for ally code: {ally_code}..."
            )
            units_data, gear_data, player_data = self._fetch_game_data(ally_code)

            self.progress.update("Preparing kyrotech analyzers...")
            roster_analyzer = self._build_roster_analyzer(gear_data)

            units_by_id = self._get_unit_service().build_units_lookup(units_data.data)
            self.progress.update("Analyzing all characters for totals...")
            all_results = roster_analyzer.analyze_all_characters(
                player_data.units, units_by_id, exclude_era_units=True
            )

            owned_results = [r for r in all_results if r.is_owned]
            unowned_results = [r for r in all_results if not r.is_owned]

            if include_unowned:
                self.progress.update("Formatting kyrotech analysis results...")
                return self.presenter.format_all_results(all_results, verbose=verbose)
            else:
                owned_only = [
                    (
                        result.name,
                        result.gear_level,
                        result.kyrotech_needs,
                        result.total_kyrotech,
                    )
                    for result in owned_results
                ]
                self.progress.update("Formatting kyrotech analysis results...")
                return self.presenter.format_results(
                    owned_only,
                    verbose=verbose,
                    total_owned_count=len(owned_results),
                    total_unowned_count=len(unowned_results),
                    total_owned_salvage=sum(r.total_kyrotech for r in owned_results),
                    total_unowned_salvage=sum(
                        r.total_kyrotech for r in unowned_results
                    ),
                )

        except requests.exceptions.RequestException as e:
            self._handle_request_error(e)
        except Exception as e:
            self._handle_general_error(e)

    def find_all_faction_kyrotech(
        self,
        ally_code: str,
        faction: str,
        include_unowned: bool = True,
        verbose: bool = False,
    ) -> str:
        """Find all characters with kyrotech needs for a faction, including unowned.

        Args:
            ally_code: Player's ally code
            faction: The faction to filter by (e.g., "Empire", "Rebel", "Sith")
            include_unowned: Whether to include characters the player doesn't own
            verbose: Whether to show all characters instead of top 10
        """
        try:
            self.progress.update(
                f"Starting full faction kyrotech scan for {faction} ({ally_code})..."
            )
            units_data, gear_data, player_data = self._fetch_game_data(ally_code)

            self.progress.update("Preparing faction kyrotech analyzer...")
            roster_analyzer = self._build_roster_analyzer(gear_data)

            units_by_id = self._get_unit_service().build_units_lookup(units_data.data)
            self.progress.update(
                f"Analyzing {faction} characters (include_unowned={include_unowned})..."
            )
            results = roster_analyzer.analyze_faction_all_characters(
                player_data.units,
                units_by_id,
                faction,
                include_owned=True,
                include_unowned=True,
                exclude_era_units=True,
            )

            if results:
                self.progress.update("Formatting faction kyrotech report...")
                return self._format_all_faction_kyrotech_results(
                    faction,
                    results,
                    verbose=verbose,
                    show_unowned=include_unowned,
                )
            else:
                self.progress.update("No faction kyrotech needs found.")
                return f"\nNo {faction} characters found that need kyrotech."

        except requests.exceptions.RequestException as e:
            self._handle_request_error(e)
        except Exception as e:
            self._handle_general_error(e)

    def _fetch_game_data(self, ally_code: str):
        self.progress.update("Loading game units data...")
        units_data = self.service.get_all_units()

        self.progress.update("Loading gear recipe data...")
        gear_data = self.service.get_all_gear()

        self.progress.update(f"Fetching player data for ally code: {ally_code}...")
        player_data = self.service.get_player(ally_code)

        return units_data, gear_data, player_data

    def _handle_request_error(
        self, error: requests.exceptions.RequestException
    ) -> None:
        """Handle API request errors."""
        raise AppExecutionError(f"Error fetching data: {error}") from error

    def _handle_general_error(self, error: Exception) -> None:
        """Handle general application errors."""
        raise AppExecutionError(f"Error: {error}") from error

    def _format_kyrotech_needs(self, kyrotech_needs: dict[str, int]) -> list[str]:
        lines: list[str] = []
        for salvage_id, count in kyrotech_needs.items():
            salvage_name = KYROTECH_SALVAGE_IDS.get(salvage_id, salvage_id)
            lines.append(f"  - {salvage_name}: {count}")
        return lines

    def _format_all_faction_kyrotech_results(
        self,
        faction: str,
        results,
        verbose: bool = False,
        show_unowned: bool = True,
    ) -> str:
        owned = [r for r in results if r.is_owned]
        unowned = [r for r in results if not r.is_owned]

        display_source = results if show_unowned else owned
        displayed = display_source if verbose else display_source[:10]
        shown_ids = {r.base_id for r in displayed}
        displayed_owned = [r for r in owned if r.base_id in shown_ids]
        displayed_unowned = (
            [r for r in unowned if r.base_id in shown_ids] if show_unowned else []
        )

        lines = [
            "",
            f"{'='*60}",
            f"{faction} Characters by Kyrotech Needs",
            f"{'='*60}",
        ]

        if displayed_owned:
            lines.append("\n--- OWNED CHARACTERS ---")
            for result in displayed_owned:
                lines.append(
                    f"{result.name} (G{result.gear_level}): {result.total_kyrotech} total"
                )
                lines.extend(self._format_kyrotech_needs(result.kyrotech_needs))

        if displayed_unowned:
            lines.append("\n--- NOT OWNED (Full G1-G13) ---")
            for result in displayed_unowned:
                lines.append(f"{result.name}: {result.total_kyrotech} total")
                lines.extend(self._format_kyrotech_needs(result.kyrotech_needs))

        owned_total = sum(r.total_kyrotech for r in owned)
        unowned_total = sum(r.total_kyrotech for r in unowned)
        overall_total = owned_total + unowned_total

        lines.append(f"\n{'='*60}")
        lines.append(f"Total owned characters needing kyros: {len(owned)}")
        lines.append(f"Total unowned characters needing kyros: {len(unowned)}")
        lines.append(
            f"Total kyrotech salvage needed for owned characters: {owned_total}"
        )
        lines.append(
            f"Total kyrotech salvage needed for unowned characters: {unowned_total}"
        )
        lines.append(f"Total kyrotech salvage needed overall: {overall_total}")
        lines.append(f"{'='*60}")

        return "\n".join(lines).rstrip()


class RotePlatoonApp:
    """Application for analyzing Rise of the Empire Territory Battle platoon requirements."""

    def __init__(
        self,
        api_key: str,
        progress: Optional[ProgressNotifier] = None,
        data_service: Optional[SwgohDataService] = None,
        coverage_matrix_builder: Optional[Callable[..., object]] = None,
        requirements_loader: Optional[Callable[[], object]] = None,
        platoon_roster_loader: Optional[Callable[[], object]] = None,
        coverage_analyzer_factory: Optional[Callable[..., CoverageAnalyzer]] = None,
        gap_analyzer_factory: Optional[Callable[..., GapAnalyzer]] = None,
        bottleneck_analyzer_factory: Optional[Callable[..., BottleneckAnalyzer]] = None,
        bonus_readiness_analyzer_factory: Optional[
            Callable[[], BonusReadinessAnalyzer]
        ] = None,
        roundup_analyzer_factory: Optional[Callable[..., RoundupAnalyzer]] = None,
        presenter_factory: Optional[Callable[[], RotePresenter]] = None,
    ):
        self.progress = progress or ProgressNotifier()
        self.service = data_service or SwgohDataService(api_key, progress=self.progress)
        self._coverage_matrix_builder = coverage_matrix_builder or build_coverage_matrix
        self._requirements_loader = requirements_loader or load_requirements
        self._platoon_roster_loader = platoon_roster_loader or load_platoon_roster_data
        self._coverage_analyzer_factory = coverage_analyzer_factory or CoverageAnalyzer
        self._gap_analyzer_factory = gap_analyzer_factory or GapAnalyzer
        self._bottleneck_analyzer_factory = (
            bottleneck_analyzer_factory or BottleneckAnalyzer
        )
        self._bonus_readiness_analyzer_factory = (
            bonus_readiness_analyzer_factory or BonusReadinessAnalyzer
        )
        self._roundup_analyzer_factory = roundup_analyzer_factory or RoundupAnalyzer
        self._presenter_factory = presenter_factory or RotePresenter

    def _build_presenter(self) -> RotePresenter:
        return getattr(self, "_presenter_factory", RotePresenter)()

    def _load_requirements(self):
        return getattr(self, "_requirements_loader", load_requirements)()

    def _load_platoon_roster_data(self):
        return getattr(self, "_platoon_roster_loader", load_platoon_roster_data)()

    def _build_coverage_matrix(self, **kwargs):
        builder = getattr(self, "_coverage_matrix_builder", build_coverage_matrix)
        return builder(**kwargs)

    def analyze_guild(
        self,
        ally_code: str,
        max_phase: Optional[str] = None,
        refresh: bool = False,
        output_format: str = "gaps",
        ignored_players: Optional[list[str]] = None,
        planet_identifiers: Optional[list[str]] = None,
    ) -> str:
        """Fetch guild information and analyze platoon coverage."""
        try:
            if output_format not in VALID_ROTE_OUTPUT_FORMATS:
                raise ValueError(
                    "Invalid --output-format. "
                    "Expected one of: all, coverage, gaps, owners, mine, planets, limited"
                )

            if output_format == "planets" and not planet_identifiers:
                raise ValueError(
                    "--output-format planets requires --planets with 1-3 identifiers."
                )

            if planet_identifiers and len(planet_identifiers) > 3:
                raise ValueError("Maximum of 3 planet identifiers are supported.")

            guild_id, guild_name, member_ally_codes = (
                self.service.get_guild_from_ally_code(ally_code)
            )

            self.progress.update(f"Guild: {guild_name}")
            self.progress.update(f"Guild ID: {guild_id}")
            self.progress.update(f"Members: {len(member_ally_codes)}")

            if refresh:
                self.progress.update(
                    "Invalidating player caches (--refresh specified)..."
                )
                self.service.invalidate_player_caches(member_ally_codes)

            self.progress.update("Loading unit metadata...")
            units_data = self.service.get_all_units()

            rosters = self.service.get_guild_rosters(
                member_ally_codes, delay_seconds=1.0
            )

            self.progress.update(
                f"Successfully loaded data for {len(rosters)} guild members."
            )

            self.progress.update("Building coverage matrix...")
            coverage_matrix = self._build_coverage_matrix(
                rosters=rosters,
                units_data=units_data,
                guild_name=guild_name,
                guild_id=guild_id,
                ignored_players=ignored_players,
            )

            self.progress.update(
                f"Analyzed {len(coverage_matrix.units)} unique units across roster."
            )

            self.progress.update("Loading ROTE platoon requirements...")
            requirements = self._load_requirements()

            # Special handling for planets roundup analysis
            if output_format == "planets" and planet_identifiers:
                self.progress.update(
                    "Loading platoon roster data for roundup analysis..."
                )
                roster_data = self._load_platoon_roster_data()
                self.progress.update(
                    f"Analyzing planets {', '.join(planet_identifiers)} for single-round completion..."
                )
                roundup_analyzer = self._roundup_analyzer_factory(
                    coverage_matrix, requirements, roster_data
                )
                roundup_report = roundup_analyzer.analyze_planets(planet_identifiers)
                self.progress.update("Formatting roundup report...")
                presenter = self._build_presenter()
                return presenter.format_planets_roundup(
                    roundup_report,
                    coverage_matrix.guild_name,
                    coverage_matrix.member_count,
                )

            if max_phase:
                requirements = filter_requirements_by_tier(requirements, max_phase)
                self.progress.update(
                    f"Filtered to tier {max_phase}: {len(requirements.requirements)} requirements."
                )
            else:
                self.progress.update(
                    f"Loaded {len(requirements.requirements)} platoon requirements."
                )

            if planet_identifiers:
                requirements = filter_requirements_by_planet_identifiers(
                    requirements,
                    planet_identifiers,
                )
                self.progress.update(
                    "Filtered to planets "
                    f"{', '.join(planet_identifiers)}: "
                    f"{len(requirements.requirements)} requirements."
                )

            self.progress.update("Analyzing platoon coverage...")
            analyzer = self._coverage_analyzer_factory(coverage_matrix, requirements)

            self.progress.update("Analyzing gaps and bottlenecks...")
            gap_analyzer = self._gap_analyzer_factory(coverage_matrix, requirements)
            bottleneck_analyzer = self._bottleneck_analyzer_factory(
                coverage_matrix,
                requirements,
            )

            self.progress.update("Checking bonus zone unlock status...")
            bonus_analyzer = self._bonus_readiness_analyzer_factory()
            bonus_readiness = {
                "Zeffo": bonus_analyzer.analyze_zeffo_readiness(rosters),
                "Mandalore": bonus_analyzer.analyze_mandalore_readiness(rosters),
            }

            self.progress.update(f"Formatting output: {output_format}...")
            presenter = self._build_presenter()
            requester_ally_code = int(ally_code.replace("-", ""))
            return presenter.format_results(
                analyzer,
                coverage_matrix,
                gap_analyzer,
                bottleneck_analyzer,
                output_format=output_format,
                requester_ally_code=requester_ally_code,
                bonus_readiness=bonus_readiness,
            )

        except ValueError as e:
            raise AppExecutionError(f"Error: {e}") from e
        except requests.exceptions.RequestException as e:
            raise AppExecutionError(f"Error fetching data: {e}") from e
        except Exception as e:
            raise AppExecutionError(f"Error: {e}") from e


class RoteFarmAdvisorApp:
    """Application for generating personalized ROTE farming recommendations."""

    def __init__(
        self,
        api_key: str,
        progress: Optional[ProgressNotifier] = None,
        data_service: Optional[SwgohDataService] = None,
        coverage_matrix_builder: Optional[Callable[..., object]] = None,
        requirements_loader: Optional[Callable[[], object]] = None,
        presenter_factory: Optional[Callable[[], RotePresenter]] = None,
        farm_advisor_factory: Optional[Callable[..., object]] = None,
    ):
        self.progress = progress or ProgressNotifier()
        self.service = data_service or SwgohDataService(api_key, progress=self.progress)
        self._coverage_matrix_builder = coverage_matrix_builder or build_coverage_matrix
        self._requirements_loader = requirements_loader or load_requirements
        self._presenter_factory = presenter_factory or RotePresenter
        self._farm_advisor_factory = farm_advisor_factory

    def _build_coverage_matrix(self, **kwargs):
        builder = getattr(self, "_coverage_matrix_builder", build_coverage_matrix)
        return builder(**kwargs)

    def _load_requirements(self):
        return getattr(self, "_requirements_loader", load_requirements)()

    def _build_presenter(self) -> RotePresenter:
        return getattr(self, "_presenter_factory", RotePresenter)()

    def _build_farm_advisor(self, coverage_matrix, requirements):
        advisor_factory = getattr(self, "_farm_advisor_factory", None)
        if advisor_factory is None:
            from .rote_farm_advisor import FarmAdvisor

            advisor_factory = FarmAdvisor
        return advisor_factory(coverage_matrix, requirements)

    def recommend_for_player(
        self,
        ally_code: str,
        max_phase: Optional[str] = None,
        max_recommendations: int = 15,
        include_unowned: bool = False,
    ) -> str:
        """Generate personalized farm recommendations for a player."""
        try:
            # Get player's guild info
            guild_id, guild_name, member_ally_codes = (
                self.service.get_guild_from_ally_code(ally_code)
            )

            self.progress.update(f"Guild: {guild_name}")
            self.progress.update(f"Guild ID: {guild_id}")
            self.progress.update(f"Members: {len(member_ally_codes)}")

            self.progress.update("Loading unit metadata...")
            units_data = self.service.get_all_units()

            self.progress.update("Loading guild rosters...")
            rosters = self.service.get_guild_rosters(
                member_ally_codes, delay_seconds=1.0
            )
            self.progress.update(f"Loaded data for {len(rosters)} guild members.")

            # Find the target player's roster
            self.progress.update("Locating target player roster in guild data...")
            target_roster = None
            ally_code_int = int(ally_code.replace("-", ""))
            for roster in rosters:
                if roster.data.ally_code == ally_code_int:
                    target_roster = roster
                    break

            if target_roster is None:
                raise AppExecutionError(
                    f"Error: Could not find player with ally code {ally_code} in guild."
                )

            self.progress.update(
                f"Analyzing recommendations for: {target_roster.data.name}"
            )

            self.progress.update("Building coverage matrix...")
            coverage_matrix = self._build_coverage_matrix(
                rosters=rosters,
                units_data=units_data,
                guild_name=guild_name,
                guild_id=guild_id,
            )

            self.progress.update("Loading ROTE platoon requirements...")
            requirements = self._load_requirements()

            if max_phase:
                requirements = filter_requirements_by_tier(requirements, max_phase)
                self.progress.update(
                    f"Filtered to tier {max_phase}: {len(requirements.requirements)} requirements."
                )

            self.progress.update("Generating personalized recommendations...")
            self.progress.update("Building advisor model...")
            advisor = self._build_farm_advisor(coverage_matrix, requirements)
            report = advisor.get_player_recommendations(
                target_roster,
                max_recommendations=max_recommendations,
                include_unowned=include_unowned,
            )
            report.max_phase = max_phase

            self.progress.update("Formatting farm recommendation report...")
            presenter = self._build_presenter()
            return presenter.format_personal_farm_report(report)

        except ValueError as e:
            raise AppExecutionError(f"Error: {e}") from e
        except requests.exceptions.RequestException as e:
            raise AppExecutionError(f"Error fetching data: {e}") from e
        except Exception as e:
            raise AppExecutionError(f"Error: {e}") from e


class RotePlatoonOptimizerApp:
    """Application for analyzing which platoon operations a guild can complete."""

    def __init__(
        self,
        api_key: str,
        progress: Optional[ProgressNotifier] = None,
        data_service: Optional[SwgohDataService] = None,
        coverage_matrix_builder: Optional[Callable[..., object]] = None,
        platoon_roster_loader: Optional[Callable[[], object]] = None,
        optimizer_factory: Optional[Callable[..., RotePlatoonOptimizer]] = None,
        operations_report_formatter: Optional[Callable[..., str]] = None,
    ):
        self.progress = progress or ProgressNotifier()
        self.service = data_service or SwgohDataService(api_key, progress=self.progress)
        self._coverage_matrix_builder = coverage_matrix_builder or build_coverage_matrix
        self._platoon_roster_loader = platoon_roster_loader or load_platoon_roster_data
        self._optimizer_factory = optimizer_factory or RotePlatoonOptimizer
        self._operations_report_formatter = (
            operations_report_formatter or format_operations_report
        )

    def _build_coverage_matrix(self, **kwargs):
        builder = getattr(self, "_coverage_matrix_builder", build_coverage_matrix)
        return builder(**kwargs)

    def _load_platoon_roster_data(self):
        return getattr(self, "_platoon_roster_loader", load_platoon_roster_data)()

    def analyze_guild(
        self,
        ally_code: str,
        max_phase: Optional[int] = None,
        refresh: bool = False,
        ignored_players: Optional[list[str]] = None,
    ) -> str:
        """Analyze which operations a guild can complete to maximize GP."""
        try:
            guild_id, guild_name, member_ally_codes = (
                self.service.get_guild_from_ally_code(ally_code)
            )
            self.progress.update(
                f"Guild: {guild_name} ({len(member_ally_codes)} members)"
            )

            if refresh:
                self.progress.update("Invalidating player caches...")
                self.service.invalidate_player_caches(member_ally_codes)

            self.progress.update("Loading unit metadata...")
            units_data = self.service.get_all_units()

            rosters = self.service.get_guild_rosters(
                member_ally_codes, delay_seconds=1.0
            )
            self.progress.update(f"Loaded data for {len(rosters)} guild members.")

            self.progress.update("Building coverage matrix...")
            coverage_matrix = self._build_coverage_matrix(
                rosters=rosters,
                units_data=units_data,
                guild_name=guild_name,
                guild_id=guild_id,
                ignored_players=ignored_players,
            )

            self.progress.update("Loading platoon roster data...")
            roster_data = self._load_platoon_roster_data()

            self.progress.update("Analyzing operations...")
            optimizer = self._optimizer_factory(coverage_matrix, roster_data)
            analyses = optimizer.analyze_all(max_phase=max_phase)

            self.progress.update("Formatting results...")
            return self._operations_report_formatter(
                guild_name=guild_name,
                member_count=coverage_matrix.member_count,
                analyses=analyses,
                max_phase=max_phase,
            )

        except ValueError as e:
            raise AppExecutionError(f"Error: {e}") from e
        except requests.exceptions.RequestException as e:
            raise AppExecutionError(f"Error fetching data: {e}") from e
        except Exception as e:
            raise AppExecutionError(f"Error: {e}") from e


class JourneyGuidePathApp:
    """Application for recommending Journey Guide unlock paths."""

    def __init__(self, api_key: str, progress: Optional[ProgressNotifier] = None):
        self.progress = progress or ProgressNotifier()
        self.service = SwgohDataService(api_key, progress=self.progress)
        self.advisor = JourneyGuideAdvisor()

    def analyze_player(
        self,
        ally_code: str,
        target_gl: Optional[str] = None,
        top_n: int = 3,
        include_unowned: bool = True,
        target_kind: Optional[str] = None,
    ) -> str:
        """Rank Journey Guide paths for a player and return a formatted report."""
        try:
            self.progress.update("Loading unit metadata...")
            units_data = self.service.get_all_units()
            self.progress.update(f"Fetching player data for ally code: {ally_code}...")
            player_data = self.service.get_player(ally_code)
            self.progress.update("Scoring Journey Guide paths...")
            report = self.advisor.analyze(
                player=player_data,
                units_data=units_data,
                target_gl=target_gl,
                top_n=top_n,
                include_unowned=include_unowned,
                target_kind=target_kind,
            )
            return self.advisor.format_report(report)
        except ValueError as e:
            raise AppExecutionError(f"Error: {e}") from e
        except requests.exceptions.RequestException as e:
            raise AppExecutionError(f"Error fetching data: {e}") from e
        except Exception as e:
            raise AppExecutionError(f"Error: {e}") from e


def build_kyrotech_app(
    api_key: str,
    progress: Optional[ProgressNotifier] = None,
) -> KyrotechAnalysisApp:
    """Composition root for Kyrotech app dependencies."""
    if progress is None:
        return KyrotechAnalysisApp(api_key)
    return KyrotechAnalysisApp(api_key, progress)


def build_rote_platoon_app(
    api_key: str,
    progress: Optional[ProgressNotifier] = None,
) -> RotePlatoonApp:
    """Composition root for ROTE platoon app dependencies."""
    if progress is None:
        return RotePlatoonApp(api_key)
    return RotePlatoonApp(api_key, progress)


def build_rote_farm_app(
    api_key: str,
    progress: Optional[ProgressNotifier] = None,
) -> RoteFarmAdvisorApp:
    """Composition root for ROTE farm advisor app dependencies."""
    if progress is None:
        return RoteFarmAdvisorApp(api_key)
    return RoteFarmAdvisorApp(api_key, progress)


def build_rote_operations_app(
    api_key: str,
    progress: Optional[ProgressNotifier] = None,
) -> RotePlatoonOptimizerApp:
    """Composition root for ROTE operations app dependencies."""
    if progress is None:
        return RotePlatoonOptimizerApp(api_key)
    return RotePlatoonOptimizerApp(api_key, progress)


def build_journey_guide_app(
    api_key: str,
    progress: Optional[ProgressNotifier] = None,
) -> JourneyGuidePathApp:
    """Composition root for Journey Guide app dependencies."""
    if progress is None:
        return JourneyGuidePathApp(api_key)
    return JourneyGuidePathApp(api_key, progress)


def print_usage():
    """Print usage information."""
    print("Usage: python app.py <command> [arguments]")
    print()
    print("Commands:")
    print(
        "  kyrotech <ally_code>      Analyze a player's roster for kyrotech requirements"
    )
    print(
        "                            --verbose: Show all matching characters (default top 10)"
    )
    print(
        "  rote_platoon <ally_code> [--max-phase N] [--refresh] [--output-format FORMAT] [--planets DS#,LS#,N#] [--ignore-players PLAYER1,PLAYER2,...]"
    )
    print("                            Analyze guild for RotE platoon requirements")
    print("                            --max-phase: Limit analysis to phases up to N")
    print("                                         (e.g., 4, 3b, 5)")
    print(
        "                            --output-format: all|coverage|gaps|owners|mine|planets|limited"
    )
    print("                                             (default: gaps)")
    print(
        "                            --planets: Optional list (max 3) of planet identifiers"
    )
    print("                                       (e.g., DS1,N1,LS1 or LS3B for bonus)")
    print(
        "                            --refresh:   Force fresh data from API (ignore cache)"
    )
    print(
        "                            --ignore-players: Exclude players by name or ally code"
    )
    print()
    print(
        "  rote_limited <ally_code> [--max-phase N] [--refresh] [--ignore-players PLAYER1,PLAYER2,...]"
    )
    print(
        "                            List members with count of limited-availability character requirements"
    )
    print()
    print(
        "  rote_farm <ally_code> [--max-phase N] [--max-recommendations N] [--include-unowned]"
    )
    print(
        "                            Personal farm recommendations based on guild needs"
    )
    print("                            --max-phase: Limit analysis to phases up to N")
    print(
        "                            --max-recommendations: Max units to recommend (default 15)"
    )
    print("                            --include-unowned: Include units you don't own")
    print()
    print(
        "  journey_guide|journey-guide <ally_code> [--target TARGET_NAME] [--top N] [--owned-only]"
    )
    print("                            Rank Journey Guide unlock paths for one player")
    print(
        "                            --target: Limit analysis to one target by name match"
    )
    print(
        "                            --top: Number of ranked paths to show (default: 3)"
    )
    print("                            --owned-only: Deprioritize unowned units")
    print()
    print(
        "  gl_path|gl-path <ally_code> [--target TARGET_NAME] [--top N] [--owned-only]"
    )
    print(
        "                            Rank Galactic Legend paths from Journey Guide data"
    )
    print(
        "                            --target: Limit analysis to one GL by name match"
    )
    print(
        "                            --top: Number of ranked paths to show (default: 3)"
    )
    print("                            --owned-only: Deprioritize unowned units")
    print()
    print("Examples:")
    print("  python app.py kyrotech 123-456-789")
    print("  python app.py rote_platoon 123-456-789")
    print("  python app.py rote_platoon 123-456-789 --max-phase 4")
    print(
        "  python app.py rote_platoon 123-456-789 --output-format planets --planets DS1,N1,LS1"
    )
    print(
        "  python app.py rote_platoon 123-456-789 --output-format planets --planets LS3B"
    )
    print("  python app.py rote_platoon 123-456-789 --refresh")
    print("  python app.py rote_farm 123-456-789 --max-phase 4")
    print("  python app.py journey-guide 123-456-789 --top 5")
    print('  python app.py journey-guide 123-456-789 --target "Jedi Master Kenobi"')
    print("  python app.py gl-path 123-456-789 --top 5")
    print('  python app.py gl-path 123-456-789 --target "Jedi Master Kenobi"')


def run_kyrotech():
    """Entry point for kyrotech CLI command."""
    if len(sys.argv) < 2:
        print(
            "Usage: kyrotech <ally_code> [--faction FACTION_NAME] [--include-unowned] [--verbose]"
        )
        print("Example: kyrotech 123-456-789")
        print("         kyrotech 123-456-789 --faction Empire")
        print("         kyrotech 123-456-789 --include-unowned")
        print("         kyrotech 123-456-789 --verbose")
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        print("Please create a .env file with your API key")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    faction = None
    include_unowned = "--include-unowned" in sys.argv
    verbose = "--verbose" in sys.argv

    for i, arg in enumerate(sys.argv[options_start:], start=options_start):
        if arg == "--faction" and i + 1 < len(sys.argv):
            faction = sys.argv[i + 1]
            break

    app = build_kyrotech_app(SWGOH_API_KEY)
    try:
        if faction:
            output = app.find_all_faction_kyrotech(
                ally_code, faction, include_unowned, verbose
            )
        else:
            output = app.analyze_player(ally_code, include_unowned, verbose)
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def _parse_ally_code_arg(argv: list[str]) -> tuple[str, int]:
    """Parse ally code from positional or --ally-code/-a option formats."""
    if len(argv) < 2:
        raise ValueError("Missing ally code.")

    first = argv[1]
    if first in {"--ally-code", "-a"}:
        if len(argv) < 3 or argv[2].startswith("--"):
            raise ValueError("--ally-code requires a value.")
        return argv[2], 3

    if first.startswith("--ally-code="):
        value = first.split("=", 1)[1].strip()
        if not value:
            raise ValueError("--ally-code requires a value.")
        return value, 2

    if first.startswith("-"):
        raise ValueError(
            "Missing ally code. Use positional <ally_code> or --ally-code <ally_code>."
        )

    return first, 2


def _parse_rote_platoon_args(start_index: int) -> dict[str, object]:
    """Parse rote-platoon options."""
    max_phase = None
    refresh = False
    output_format_arg = None
    ignored_players: list[str] = []
    planet_identifiers: list[str] = []

    i = start_index
    while i < len(sys.argv):
        arg = sys.argv[i]

        if arg == "--max-phase" and i + 1 < len(sys.argv):
            max_phase = sys.argv[i + 1]
            i += 2
            continue

        if arg == "--refresh":
            refresh = True
            i += 1
            continue

        if arg == "--output-format" and i + 1 < len(sys.argv):
            output_format_arg = sys.argv[i + 1].lower()
            i += 2
            continue

        if arg in {"--by-territory", "--show-owners"}:
            raise ValueError(f"{arg} has been retired. Use --output-format instead.")

        if arg in {"--ignore-players", "--ignored-players"}:
            i += 1
            ignored_chunks: list[str] = []
            while i < len(sys.argv) and not sys.argv[i].startswith("--"):
                ignored_chunks.append(sys.argv[i])
                i += 1

            ignored_text = " ".join(ignored_chunks)
            ignored_players = [
                p.strip()
                for p in ignored_text.replace(";", ",").split(",")
                if p.strip()
            ]
            if ignored_players:
                print(f"Ignoring players: {', '.join(ignored_players)}")
            continue

        if arg == "--planets":
            i += 1
            planet_chunks: list[str] = []
            while i < len(sys.argv) and not sys.argv[i].startswith("--"):
                planet_chunks.append(sys.argv[i])
                i += 1

            planet_text = " ".join(planet_chunks)
            planet_identifiers = [
                p.strip().upper()
                for p in planet_text.replace(";", ",").replace(" ", ",").split(",")
                if p.strip()
            ]
            if len(planet_identifiers) > 3:
                raise ValueError("--planets accepts at most 3 identifiers.")
            continue

        i += 1

    output_format = output_format_arg or "gaps"

    return {
        "max_phase": max_phase,
        "refresh": refresh,
        "output_format": output_format,
        "ignored_players": ignored_players,
        "planet_identifiers": planet_identifiers,
    }


def run_rote_platoon():
    """Entry point for rote-platoon CLI command."""
    if len(sys.argv) < 2:
        print(
            "Usage: rote-platoon <ally_code> [--max-phase N] [--refresh] [--output-format FORMAT] [--ignore-players PLAYER1,PLAYER2,...]"
        )
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        print("Please create a .env file with your API key")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    try:
        options = _parse_rote_platoon_args(start_index=options_start)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    app = build_rote_platoon_app(SWGOH_API_KEY)
    try:
        output = app.analyze_guild(
            ally_code,
            max_phase=options["max_phase"],
            refresh=options["refresh"],
            output_format=options["output_format"],
            ignored_players=options["ignored_players"],
            planet_identifiers=options["planet_identifiers"],
        )
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def run_rote_limited():
    """Entry point for rote-limited CLI command."""
    if len(sys.argv) < 2:
        print(
            "Usage: rote-limited <ally_code> [--max-phase N] [--refresh] [--ignore-players PLAYER1,PLAYER2,...]"
        )
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        print("Please create a .env file with your API key")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    try:
        options = _parse_rote_platoon_args(start_index=options_start)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    app = build_rote_platoon_app(SWGOH_API_KEY)
    try:
        output = app.analyze_guild(
            ally_code,
            max_phase=options["max_phase"],
            refresh=options["refresh"],
            output_format="limited",
            ignored_players=options["ignored_players"],
            planet_identifiers=options["planet_identifiers"],
        )
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def run_rote_farm():
    """Entry point for rote-farm CLI command."""
    if len(sys.argv) < 2:
        print(
            "Usage: rote-farm <ally_code> [--max-phase N] [--max-recommendations N] [--include-unowned]"
        )
        print()
        print("Options:")
        print("  --max-phase N         Limit to phases 1-N (default: all)")
        print(
            "  --max-recommendations N  Maximum recommendations to show (default: 15)"
        )
        print("  --include-unowned     Include units you don't own yet")
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        print("Please create a .env file with your API key")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    max_phase = None
    max_recommendations = 15
    include_unowned = False

    for i, arg in enumerate(sys.argv[options_start:], start=options_start):
        if arg == "--max-phase" and i + 1 < len(sys.argv):
            max_phase = sys.argv[i + 1]
        elif arg == "--max-recommendations" and i + 1 < len(sys.argv):
            max_recommendations = int(sys.argv[i + 1])
        elif arg == "--include-unowned":
            include_unowned = True

    app = build_rote_farm_app(SWGOH_API_KEY)
    try:
        output = app.recommend_for_player(
            ally_code,
            max_phase=max_phase,
            max_recommendations=max_recommendations,
            include_unowned=include_unowned,
        )
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def run_rote_operations():
    """Entry point for rote-operations CLI command."""
    if len(sys.argv) < 2:
        print(
            "Usage: rote-operations <ally_code> [--max-phase N] [--refresh] [--ignore-players PLAYER1,PLAYER2,...]"
        )
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    max_phase = None
    refresh = False
    ignored_players = None
    i = options_start
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--max-phase" and i + 1 < len(sys.argv):
            max_phase = int(sys.argv[i + 1])
            i += 2
            continue
        if arg == "--refresh":
            refresh = True
        if arg in {"--ignore-players", "--ignored-players"} and i + 1 < len(sys.argv):
            players = []
            j = i + 1
            while j < len(sys.argv) and not sys.argv[j].startswith("--"):
                players.extend(p.strip() for p in sys.argv[j].split(",") if p.strip())
                j += 1
            ignored_players = players if players else None
            i = j
            continue
        i += 1

    app = build_rote_operations_app(SWGOH_API_KEY)
    try:
        output = app.analyze_guild(
            ally_code,
            max_phase=max_phase,
            refresh=refresh,
            ignored_players=ignored_players,
        )
        # Use utf-8 encoding to support Unicode characters like checkmarks
        sys.stdout.reconfigure(encoding="utf-8")
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def run_journey_guide(target_kind: Optional[str] = None):
    """Entry point for journey-guide and filtered path commands."""
    if len(sys.argv) < 2:
        print(
            "Usage: journey-guide <ally_code> [--target TARGET_NAME] [--top N] [--owned-only]"
        )
        sys.exit(1)

    if not SWGOH_API_KEY:
        print("Error: SWGOH_API_KEY not found in environment variables")
        print("Please create a .env file with your API key")
        sys.exit(1)

    try:
        ally_code, options_start = _parse_ally_code_arg(sys.argv)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    target_gl = None
    top_n = 3
    include_unowned = True
    i = options_start

    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--target" and i + 1 < len(sys.argv):
            target_gl = sys.argv[i + 1]
            i += 2
            continue
        if arg == "--top" and i + 1 < len(sys.argv):
            top_n = int(sys.argv[i + 1])
            i += 2
            continue
        if arg == "--owned-only":
            include_unowned = False
        i += 1

    app = build_journey_guide_app(SWGOH_API_KEY)
    try:
        output = app.analyze_player(
            ally_code=ally_code,
            target_gl=target_gl,
            top_n=top_n,
            include_unowned=include_unowned,
            target_kind=target_kind,
        )
        print(output)
    except AppExecutionError as e:
        print(str(e))
        traceback.print_exc()
        sys.exit(1)


def run_gl_path():
    """Entry point for gl-path CLI command."""
    run_journey_guide(target_kind="galactic_legend")


def main():
    """Main entry point for the application."""
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(1)

    command = sys.argv[1].lower()

    handlers = {
        "kyrotech": run_kyrotech,
        "rote_platoon": run_rote_platoon,
        "rote-platoon": run_rote_platoon,
        "rote_limited": run_rote_limited,
        "rote-limited": run_rote_limited,
        "rote_farm": run_rote_farm,
        "rote-farm": run_rote_farm,
        "rote_operations": run_rote_operations,
        "rote-operations": run_rote_operations,
        "journey_guide": run_journey_guide,
        "journey-guide": run_journey_guide,
        "gl_path": run_gl_path,
        "gl-path": run_gl_path,
    }

    handler = handlers.get(command)
    if handler is None:
        print(f"Unknown command: {command}")
        print()
        print_usage()
        sys.exit(1)

    # Preserve support for `python app.py <command> ...` by stripping the command
    # token so dedicated entry points can parse argv consistently.
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    handler()


if __name__ == "__main__":
    main()
