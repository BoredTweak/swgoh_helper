"""Shared unit-resolution and ownership helper service for SWGOH analyzers."""

from typing import Callable, Dict, List, Optional, Protocol

from ..constants import SHIP_STAR_REQUIREMENT
from ..models import CombatType, Unit, UnitsResponse
from ..models.rote import CoverageMatrix, PlayerUnitInfo

UnitPool = Dict[str, Dict[int, PlayerUnitInfo]]
RelicPool = Dict[int, Dict[int, PlayerUnitInfo]]


class UnitsRepositoryLike(Protocol):
    """Minimal protocol for loading unit metadata on demand."""

    def get_all_units(self) -> UnitsResponse: ...

    def get_unit_by_id(self, base_id: str) -> Optional[Unit]: ...


class UnitService:
    """Encapsulates unit lookup, threshold, metadata, and pool logic."""

    @staticmethod
    def is_ship_combat_type(combat_type: object | None) -> bool:
        """Return True when combat type denotes a ship."""
        return combat_type == CombatType.SHIP

    @staticmethod
    def is_character_combat_type(combat_type: object | None) -> bool:
        """Return True when combat type denotes a character."""
        return combat_type == CombatType.CHARACTER

    @classmethod
    def is_ship_unit(cls, unit: Unit | None) -> bool:
        """Return True when unit metadata denotes a ship."""
        return bool(unit and cls.is_ship_combat_type(unit.combat_type))

    @classmethod
    def is_character_unit(cls, unit: Unit | None) -> bool:
        """Return True when unit metadata denotes a character."""
        return bool(unit and cls.is_character_combat_type(unit.combat_type))

    def __init__(
        self,
        coverage_matrix: Optional[CoverageMatrix] = None,
        units_repository: Optional[UnitsRepositoryLike] = None,
        name_normalizer: Optional[Callable[[str], str]] = None,
    ):
        self.matrix = coverage_matrix
        self._units_repository = units_repository
        self._units_lookup: Dict[str, Unit] = {}
        self._name_to_id: Dict[str, str] = {}
        self._name_normalizer = name_normalizer or self._default_normalize_name

        if self.matrix is not None:
            self._name_to_id.update(
                {
                    self._normalize_name(coverage.unit_name): unit_id
                    for unit_id, coverage in self.matrix.units.items()
                }
            )

    @staticmethod
    def _default_normalize_name(name: str) -> str:
        return name.lower().strip()

    def _normalize_name(self, name: str) -> str:
        return self._name_normalizer(name)

    @staticmethod
    def _sort_players(players: List[PlayerUnitInfo]) -> List[PlayerUnitInfo]:
        return sorted(
            players,
            key=lambda player: (player.relic_tier, player.player_name.casefold()),
        )

    def _coverage_for_unit_id(self, unit_id: str):
        if self.matrix is None:
            return None
        return self.matrix.get_coverage(unit_id)

    def _combat_type_for_unit_id(self, unit_id: str) -> Optional[CombatType]:
        coverage = self._coverage_for_unit_id(unit_id)
        if coverage is not None:
            return coverage.combat_type
        unit = self.get_unit_by_id(unit_id)
        return unit.combat_type if unit is not None else None

    def _resolve_matrix_threshold(
        self, unit_ref: str, min_relic: int
    ) -> tuple[Optional[str], Optional[int]]:
        if self.matrix is None:
            return None, None
        unit_id = self.resolve_unit_id(unit_ref)
        if unit_id is None:
            return None, None
        return unit_id, self.effective_threshold(unit_id, min_relic)

    def build_units_lookup(self, units: List[Unit]) -> Dict[str, Unit]:
        """Build a base_id -> Unit lookup dictionary."""
        return {unit.base_id: unit for unit in units}

    def build_name_index(
        self,
        units: List[Unit],
        normalizer: Optional[Callable[[str], str]] = None,
    ) -> Dict[str, Unit]:
        """Build a normalized-name -> Unit index."""
        normalize = normalizer or self._normalize_name
        return {normalize(unit.name): unit for unit in units}

    def resolve_unit_by_name(
        self,
        unit_name: str,
        name_index: Dict[str, Unit],
        normalizer: Optional[Callable[[str], str]] = None,
        allow_partial: bool = True,
    ) -> Optional[Unit]:
        """Resolve a unit from a normalized name index with optional partial matching."""
        normalize = normalizer or self._normalize_name
        key = normalize(unit_name)
        exact = name_index.get(key)
        if exact is not None:
            return exact
        if not allow_partial:
            return None
        return next((unit for name, unit in name_index.items() if key in name), None)

    def _register_units(self, units: List[Unit]) -> None:
        """Cache units and extend name-to-id lookup for metadata resolution."""
        self._units_lookup.update(self.build_units_lookup(units))
        for unit in units:
            normalized = self._normalize_name(unit.name)
            if normalized not in self._name_to_id:
                self._name_to_id[normalized] = unit.base_id

    def _ensure_units_loaded(self) -> None:
        """Lazy-load unit metadata from repository when available."""
        if self._units_lookup or self._units_repository is None:
            return
        self._register_units(self._units_repository.get_all_units().data)

    def get_unit_by_id(self, unit_id: str) -> Optional[Unit]:
        """Get unit metadata by id from cache or repository."""
        self._ensure_units_loaded()
        cached = self._units_lookup.get(unit_id)
        if cached is not None:
            return cached

        if self._units_repository is None:
            return None

        fetched = self._units_repository.get_unit_by_id(unit_id)
        if fetched is not None:
            self._register_units([fetched])
        return fetched

    def resolve_unit_id(self, unit_ref: str) -> Optional[str]:
        """Resolve roster value to unit_id (ID-first, name fallback)."""
        if self.matrix is not None and unit_ref in self.matrix.units:
            return unit_ref

        self._ensure_units_loaded()
        if unit_ref in self._units_lookup:
            return unit_ref

        return self._name_to_id.get(self._normalize_name(unit_ref))

    def canonical_unit_key(self, unit_ref: str) -> str:
        """Return resolved unit_id or normalized fallback key."""
        return self.resolve_unit_id(unit_ref) or self._normalize_name(unit_ref)

    def display_name(self, unit_ref: str) -> str:
        """Return readable unit name for reports."""
        unit_id = self.resolve_unit_id(unit_ref)
        if unit_id is None:
            return unit_ref

        coverage = self._coverage_for_unit_id(unit_id)
        if coverage is not None:
            return coverage.unit_name

        unit = self.get_unit_by_id(unit_id)
        return unit.name if unit is not None else unit_ref

    def effective_threshold(self, unit_id: str, min_relic: int) -> int:
        """Use 7-star threshold for ships, territory relic requirement for characters."""
        if self.is_ship_combat_type(self._combat_type_for_unit_id(unit_id)):
            return SHIP_STAR_REQUIREMENT

        return min_relic

    def owner_count(self, unit_ref: str, min_relic: int) -> int:
        """Get count of players who own unit at required threshold."""
        unit_id, threshold = self._resolve_matrix_threshold(unit_ref, min_relic)
        if unit_id is None or threshold is None:
            return 0

        assert self.matrix is not None
        return self.matrix.get_count_at_relic(unit_id, threshold)

    def owners_at_relic(self, unit_ref: str, min_relic: int) -> List[str]:
        """Get sorted owner names who meet required threshold."""
        unit_id, threshold = self._resolve_matrix_threshold(unit_ref, min_relic)
        if unit_id is None or threshold is None:
            return []

        assert self.matrix is not None
        players = self.matrix.get_players_at_relic(unit_id, threshold)
        return sorted({player.player_name for player in players})

    def eligible_players_from_pool(
        self,
        unit_id: Optional[str],
        min_relic: int,
        unit_pool: UnitPool,
    ) -> List[PlayerUnitInfo]:
        """Return currently unassigned players that satisfy the requirement."""
        if unit_id is None:
            return []
        threshold = self.effective_threshold(unit_id, min_relic)
        available_players = unit_pool.get(unit_id, {}).values()
        eligible = [
            player for player in available_players if player.relic_tier >= threshold
        ]
        return self._sort_players(eligible)

    def build_unit_pool(self) -> UnitPool:
        """Build mutable per-unit owner pool for cross-operation assignment."""
        if self.matrix is None:
            return {}
        unit_pool: UnitPool = {}
        for unit_id, coverage in self.matrix.units.items():
            owners = {player.ally_code: player for player in coverage.all_players()}
            if owners:
                unit_pool[unit_id] = owners
        return unit_pool

    def consume_players(
        self,
        unit_id: Optional[str],
        selected_players: List[PlayerUnitInfo],
        unit_pool: UnitPool,
    ) -> None:
        """Remove assigned players from a shared per-unit owner pool."""
        if unit_id is None or not selected_players:
            return

        owners = unit_pool.get(unit_id)
        if owners is None:
            return

        for player in selected_players:
            owners.pop(player.ally_code, None)

    def build_relic_pool(self, unit_id: str) -> RelicPool:
        """Build mutable relic-tier keyed pool for a specific unit."""
        if self.matrix is None:
            return {}
        coverage = self.matrix.get_coverage(unit_id)
        if coverage is None:
            return {}
        return {
            relic_tier: {player.ally_code: player for player in players}
            for relic_tier, players in coverage.players_by_relic.items()
        }

    def eligible_players_from_relic_pool(
        self,
        relic_pool: RelicPool,
        threshold: int,
    ) -> List[PlayerUnitInfo]:
        """Return players from relic pool meeting the provided threshold."""
        eligible_players: List[PlayerUnitInfo] = []
        for relic_tier, players in relic_pool.items():
            if relic_tier >= threshold:
                eligible_players.extend(players.values())
        return self._sort_players(eligible_players)

    def consume_players_from_relic_pool(
        self,
        relic_pool: RelicPool,
        selected_players: List[PlayerUnitInfo],
    ) -> None:
        """Consume players from a relic-tier keyed pool."""
        for player in selected_players:
            relic_pool.get(player.relic_tier, {}).pop(player.ally_code, None)

    def is_ship(self, unit_ref: str) -> bool:
        """Return whether the resolved unit is a ship."""
        unit_id = self.resolve_unit_id(unit_ref)
        if unit_id is None:
            return False

        return self.is_ship_combat_type(self._combat_type_for_unit_id(unit_id))
