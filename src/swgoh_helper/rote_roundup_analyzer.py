"""ROTE planets roundup analysis for single-round completion checks."""

from collections import Counter
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, computed_field

from .constants import LIMITED_AVAILABILITY_BASE_THRESHOLD
from .models.rote import (
    CoverageMatrix,
    PlayerUnitInfo,
    RotePlatoonRosterData,
    TerritoryPlatoonData,
)
from .rote_coverage import _normalize_planet_identifier
from .rote_limited_availability_service import LimitedAvailabilityService
from .services.unit_service import UnitService


class RoundupBlockingUnit(BaseModel):
    unit_name: str
    needed: int
    available: int

    @computed_field
    @property
    def shortage(self) -> int:
        return self.needed - self.available


class RoundupLimitedUnit(BaseModel):
    unit_name: str
    needed: int
    available: int
    deployable_players: List[str] = Field(default_factory=list)

    @computed_field
    @property
    def buffer(self) -> int:
        return self.available - self.needed


class RoundupOperationStatus(BaseModel):
    territory: str
    operation_num: int
    total_slots: int
    fillable_slots: int
    blocking_units: List[RoundupBlockingUnit] = Field(default_factory=list)
    limited_units: List[RoundupLimitedUnit] = Field(default_factory=list)

    @computed_field
    @property
    def is_complete(self) -> bool:
        return self.fillable_slots == self.total_slots


class RoundupPlanetStatus(BaseModel):
    territory: str
    path: str
    phase: int
    is_bonus: bool
    min_relic: int
    operations: List[RoundupOperationStatus] = Field(default_factory=list)

    @computed_field
    @property
    def total_operations(self) -> int:
        return len(self.operations)

    @computed_field
    @property
    def complete_operations(self) -> int:
        return sum(1 for op in self.operations if op.is_complete)

    @computed_field
    @property
    def all_operations_complete(self) -> bool:
        return self.complete_operations == self.total_operations


class RoundupAggregateRequirement(BaseModel):
    unit_id: str
    unit_name: str
    min_relic: int
    is_ship: bool
    needed: int
    available: int
    shared_available: int | None = None
    territories: List[str] = Field(default_factory=list)
    deployable_players: List[str] = Field(default_factory=list)

    @computed_field
    @property
    def can_fill(self) -> bool:
        if self.shared_available is None:
            return self.available >= self.needed
        return self.shared_available >= self.needed


class RoundupReport(BaseModel):
    selected_planets: List[str] = Field(default_factory=list)
    missing_planets: List[str] = Field(default_factory=list)
    planet_statuses: List[RoundupPlanetStatus] = Field(default_factory=list)
    aggregated_requirements: List[RoundupAggregateRequirement] = Field(
        default_factory=list
    )

    @computed_field
    @property
    def completable_planets(self) -> List[str]:
        return [p.territory for p in self.planet_statuses if p.all_operations_complete]

    @computed_field
    @property
    def incomplete_planets(self) -> List[str]:
        return [
            p.territory for p in self.planet_statuses if not p.all_operations_complete
        ]

    @computed_field
    @property
    def guild_can_complete_all(self) -> bool:
        if self.missing_planets:
            return False
        return all(item.can_fill for item in self.aggregated_requirements)


class RoundupAnalyzer:
    """Analyzes multi-planet coverage for single-round completion."""

    def __init__(
        self,
        coverage_matrix: CoverageMatrix,
        requirements,
        roster_data: RotePlatoonRosterData,
    ):
        self.matrix = coverage_matrix
        self.requirements = requirements
        self.roster_data = roster_data
        self.unit_service = UnitService(self.matrix)

    def _normalize_planet_id(self, identifier: str) -> str:
        return _normalize_planet_identifier(identifier)

    def analyze_operation(
        self,
        territory: str,
        operation_num: int,
        slot_unit_ids: List[str],
        min_relic: int,
    ) -> RoundupOperationStatus:
        """Analyze fillability of a single operation with an isolated pool."""
        return self._analyze_operation_with_pool(
            territory=territory,
            operation_num=operation_num,
            slot_unit_ids=slot_unit_ids,
            min_relic=min_relic,
            unit_pool=self.unit_service.build_unit_pool(),
        )

    def _analyze_operation_with_pool(
        self,
        territory: str,
        operation_num: int,
        slot_unit_ids: List[str],
        min_relic: int,
        unit_pool: Dict[str, Dict[int, PlayerUnitInfo]],
    ) -> RoundupOperationStatus:
        """Analyze fillability of a single operation using shared mutable availability."""
        unit_counts = Counter(slot_unit_ids)
        fillable = 0
        blocking_units: List[RoundupBlockingUnit] = []
        limited_units: List[RoundupLimitedUnit] = []

        for unit_ref, needed in unit_counts.items():
            unit_id = self.unit_service.resolve_unit_id(unit_ref)
            unit_name = self.unit_service.display_name(unit_ref)
            eligible_players = self.unit_service.eligible_players_from_pool(
                unit_id,
                min_relic,
                unit_pool,
            )
            available = len(eligible_players)
            assigned_players = eligible_players[:needed]
            fillable += min(needed, available)
            self.unit_service.consume_players(unit_id, assigned_players, unit_pool)

            if available < needed:
                blocking_units.append(
                    RoundupBlockingUnit(
                        unit_name=unit_name,
                        needed=needed,
                        available=available,
                    )
                )
            elif LimitedAvailabilityService.is_limited(
                available,
                needed,
                LIMITED_AVAILABILITY_BASE_THRESHOLD,
            ):
                deployers = [player.player_name for player in eligible_players]
                limited_units.append(
                    RoundupLimitedUnit(
                        unit_name=unit_name,
                        needed=needed,
                        available=available,
                        deployable_players=deployers,
                    )
                )

        blocking_units.sort(key=lambda item: item.shortage, reverse=True)
        limited_units.sort(key=lambda item: (item.buffer, item.unit_name.casefold()))

        return RoundupOperationStatus(
            territory=territory,
            operation_num=operation_num,
            total_slots=len(slot_unit_ids),
            fillable_slots=fillable,
            blocking_units=blocking_units,
            limited_units=limited_units,
        )

    def _analyze_territories_with_shared_pool(
        self,
        territories: List[TerritoryPlatoonData],
    ) -> List[RoundupPlanetStatus]:
        """Analyze all selected territories while consuming from one shared unit pool."""
        unit_pool = self.unit_service.build_unit_pool()
        planet_statuses: List[RoundupPlanetStatus] = []

        for territory in territories:
            operations: List[RoundupOperationStatus] = []
            ordered_ops = sorted(
                territory.platoon_roster.items(),
                key=lambda pair: int(pair[0]),
            )
            for op_num, slot_names in ordered_ops:
                operations.append(
                    self._analyze_operation_with_pool(
                        territory=territory.territory,
                        operation_num=int(op_num),
                        slot_unit_ids=slot_names,
                        min_relic=territory.min_relic,
                        unit_pool=unit_pool,
                    )
                )

            planet_statuses.append(
                RoundupPlanetStatus(
                    territory=territory.territory,
                    path=territory.path.value,
                    phase=territory.phase,
                    is_bonus=territory.is_bonus,
                    min_relic=territory.min_relic,
                    operations=operations,
                )
            )

        return planet_statuses

    def analyze_territory(
        self, territory_data: TerritoryPlatoonData
    ) -> RoundupPlanetStatus:
        """Analyze all operations for a territory."""
        operations: List[RoundupOperationStatus] = []
        ordered_ops = sorted(
            territory_data.platoon_roster.items(),
            key=lambda pair: int(pair[0]),
        )
        for op_num, slot_names in ordered_ops:
            op_status = self.analyze_operation(
                territory_data.territory,
                int(op_num),
                slot_names,
                territory_data.min_relic,
            )
            operations.append(op_status)

        return RoundupPlanetStatus(
            territory=territory_data.territory,
            path=territory_data.path.value,
            phase=territory_data.phase,
            is_bonus=territory_data.is_bonus,
            min_relic=territory_data.min_relic,
            operations=operations,
        )

    def analyze_planets(self, planet_identifiers: List[str]) -> RoundupReport:
        """Analyze multiple planets for combined completion status."""
        selected = [
            normalized
            for normalized in (self._normalize_planet_id(p) for p in planet_identifiers)
            if normalized
        ]
        territories = self._match_planets_to_territories(selected)
        matched_ids = {self._get_territory_shorthand(t) for t in territories}
        missing = [planet for planet in selected if planet not in matched_ids]

        planet_statuses = self._analyze_territories_with_shared_pool(territories)
        aggregated = self._aggregate_requirements(territories)
        return RoundupReport(
            selected_planets=selected,
            missing_planets=missing,
            planet_statuses=planet_statuses,
            aggregated_requirements=aggregated,
        )

    def _aggregate_requirements(
        self,
        territories: List[TerritoryPlatoonData],
    ) -> List[RoundupAggregateRequirement]:
        aggregate_map: Dict[Tuple[str, int], RoundupAggregateRequirement] = {}

        for territory in territories:
            unit_counts = Counter(
                unit_ref
                for slot in territory.platoon_roster.values()
                for unit_ref in slot
            )
            for unit_ref, needed in unit_counts.items():
                self._append_aggregate_requirement(
                    aggregate_map,
                    territory,
                    unit_ref,
                    needed,
                )

        aggregates = list(aggregate_map.values())
        self._apply_shared_pool_to_aggregates(aggregates)
        return sorted(
            aggregates,
            key=lambda item: (
                item.can_fill,
                self._shared_shortage(item),
                item.unit_name,
            ),
        )

    def _shared_shortage(self, requirement: RoundupAggregateRequirement) -> int:
        available = (
            requirement.available
            if requirement.shared_available is None
            else requirement.shared_available
        )
        return available - requirement.needed

    def _apply_shared_pool_to_aggregates(
        self,
        aggregates: List[RoundupAggregateRequirement],
    ) -> None:
        grouped: Dict[str, List[RoundupAggregateRequirement]] = defaultdict(list)
        for requirement in aggregates:
            grouped[requirement.unit_id].append(requirement)

        for unit_id, requirements in grouped.items():
            self._apply_shared_pool_to_unit_requirements(unit_id, requirements)

    def _apply_shared_pool_to_unit_requirements(
        self,
        unit_id: str,
        requirements: List[RoundupAggregateRequirement],
    ) -> None:
        relic_pool = self.unit_service.build_relic_pool(unit_id)
        if not relic_pool:
            return

        ordered_requirements = sorted(
            requirements,
            key=lambda item: item.min_relic,
            reverse=True,
        )

        for requirement in ordered_requirements:
            threshold = self.unit_service.effective_threshold(
                unit_id,
                requirement.min_relic,
            )
            eligible_players = self.unit_service.eligible_players_from_relic_pool(
                relic_pool,
                threshold,
            )
            requirement.shared_available = len(eligible_players)
            requirement.deployable_players = sorted(
                {player.player_name for player in eligible_players}
            )
            self.unit_service.consume_players_from_relic_pool(
                relic_pool,
                eligible_players[: requirement.needed],
            )

    def _append_aggregate_requirement(
        self,
        aggregate_map: Dict[Tuple[str, int], RoundupAggregateRequirement],
        territory: TerritoryPlatoonData,
        unit_ref: str,
        needed: int,
    ) -> None:
        unit_id = self.unit_service.canonical_unit_key(unit_ref)
        unit_name = self.unit_service.display_name(unit_ref)
        min_relic = territory.min_relic
        key = (unit_id, min_relic)
        available = self.unit_service.owner_count(unit_ref, min_relic)
        deployers = self.unit_service.owners_at_relic(unit_ref, min_relic)
        is_ship = self.unit_service.is_ship(unit_ref)

        existing = aggregate_map.get(key)
        if existing is None:
            aggregate_map[key] = RoundupAggregateRequirement(
                unit_id=unit_id,
                unit_name=unit_name,
                min_relic=min_relic,
                is_ship=is_ship,
                needed=needed,
                available=available,
                shared_available=available,
                territories=[territory.territory],
                deployable_players=deployers,
            )
            return

        existing.needed += needed
        if territory.territory not in existing.territories:
            existing.territories.append(territory.territory)

    def _match_planets_to_territories(
        self,
        planet_identifiers: List[str],
    ) -> List[TerritoryPlatoonData]:
        """Match planet identifiers (e.g., DS1, N1, LS1) to territories."""
        selected = set(planet_identifiers)
        matched = [
            territory
            for territory in self.roster_data.territories
            if self._get_territory_shorthand(territory) in selected
        ]
        matched.sort(key=lambda t: (t.phase, t.path.value, t.territory.casefold()))
        return matched

    def _get_territory_shorthand(self, territory: TerritoryPlatoonData) -> str:
        """Generate short identifier for a territory (e.g., DS1, N1, LS1, LS3B)."""
        path_map = {
            "dark_side": "DS",
            "neutral": "N",
            "light_side": "LS",
        }
        path_short = path_map.get(territory.path.value, "")
        phase_str = str(territory.phase) + ("B" if territory.is_bonus else "")
        return f"{path_short}{phase_str}"
