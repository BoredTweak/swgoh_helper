"""Optimizer for ROTE platoon operations.

Analyzes guild coverage against the per-operation platoon rosters to determine
which operations (platoons) can be completed and how to maximize GP earned.
"""

from collections import Counter
from pathlib import Path
import json
from typing import List, Optional

from ...constants import LIMITED_AVAILABILITY_BASE_THRESHOLD
from ...models.rote import (
    BlockingUnit,
    CoverageMatrix,
    LowBufferUnit,
    OperationAnalysis,
    RotePlatoonRosterData,
    TerritoryOperationsAnalysis,
    TerritoryPlatoonData,
)
from .limited_availability_service import LimitedAvailabilityService
from ...services.unit_service import UnitService
from ...presentation.template_renderer import render_template


def load_platoon_roster_data(path: Optional[Path] = None) -> RotePlatoonRosterData:
    """Load the territories/platoon roster section from JSON."""
    file_path = path or Path("data") / "rote_platoon_requirements.json"
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return RotePlatoonRosterData(**data)


class RotePlatoonOptimizer:
    """Analyzes platoon operations to determine which can be completed."""

    def __init__(
        self,
        coverage_matrix: CoverageMatrix,
        roster_data: RotePlatoonRosterData,
    ):
        self.matrix = coverage_matrix
        self.roster_data = roster_data
        self.unit_service = UnitService(self.matrix)

    def analyze_operation(
        self,
        op_num: int,
        slot_unit_ids: List[str],
        min_relic: int,
    ) -> OperationAnalysis:
        """Analyze one operation's fillability."""
        unit_counts = Counter(slot_unit_ids)
        fillable = 0
        blocking: List[BlockingUnit] = []
        low_buffer: List[LowBufferUnit] = []

        for unit_ref, needed in unit_counts.items():
            available = self.unit_service.owner_count(unit_ref, min_relic)
            unit_name = self.unit_service.display_name(unit_ref)
            fillable += min(needed, available)
            if available < needed:
                blocking.append(
                    BlockingUnit(
                        unit_name=unit_name,
                        slots_needed=needed,
                        owners_available=available,
                    )
                )
                continue

            if LimitedAvailabilityService.is_limited(
                available,
                needed,
                LIMITED_AVAILABILITY_BASE_THRESHOLD,
            ):
                low_buffer.append(
                    LowBufferUnit(
                        unit_name=unit_name,
                        slots_needed=needed,
                        owners_available=available,
                        deployable_players=self.unit_service.owners_at_relic(
                            unit_ref,
                            min_relic,
                        ),
                    )
                )

        blocking.sort(key=lambda u: u.shortage, reverse=True)
        low_buffer.sort(key=lambda u: (u.buffer, u.unit_name))
        return OperationAnalysis(
            operation_num=op_num,
            total_slots=len(slot_unit_ids),
            fillable_slots=fillable,
            blocking_units=blocking,
            low_buffer_units=low_buffer,
        )

    def analyze_territory(
        self, territory: TerritoryPlatoonData
    ) -> TerritoryOperationsAnalysis:
        """Analyze all operations for one territory."""
        operations = [
            self.analyze_operation(int(op_num), slot_unit_ids, territory.min_relic)
            for op_num, slot_unit_ids in territory.platoon_roster.items()
        ]
        operations.sort(key=lambda op: op.operation_num)
        return TerritoryOperationsAnalysis(
            territory=territory.territory,
            path=territory.path,
            phase=territory.phase,
            is_bonus=territory.is_bonus,
            min_relic=territory.min_relic,
            gp_per_operation=territory.gp_per_operation,
            operations=operations,
        )

    def analyze_all(
        self, max_phase: Optional[int] = None
    ) -> List[TerritoryOperationsAnalysis]:
        """Analyze all territories, optionally limited to a max phase."""
        results = []
        for territory in self.roster_data.territories:
            if max_phase is not None and territory.phase > max_phase:
                continue
            results.append(self.analyze_territory(territory))
        return results


def format_operations_report(
    guild_name: str,
    member_count: int,
    analyses: List[TerritoryOperationsAnalysis],
    max_phase: Optional[int] = None,
) -> str:
    """Format an operations analysis as a markdown-friendly text report."""
    phase_label = f" (Phase 1–{max_phase})" if max_phase else ""
    lines = [
        f"**{guild_name}** ({member_count} members)",
        f"**Operation Planner{phase_label}**",
    ]

    total_completable = 0
    total_ops = 0
    total_gp = 0

    path_order = {"dark_side": 0, "neutral": 1, "light_side": 2}
    sorted_analyses = sorted(
        analyses,
        key=lambda a: (a.phase, path_order.get(a.path.value, 9)),
    )

    current_phase = None
    for ta in sorted_analyses:
        if ta.phase != current_phase:
            current_phase = ta.phase
            bonus_label = " (Bonus)" if ta.is_bonus else ""
            lines.append(f"\n**Phase {ta.phase}{bonus_label}**")

        path_label = {"dark_side": "DS", "neutral": "N", "light_side": "LS"}.get(
            ta.path.value, ta.path.value
        )
        gp_m = ta.gp_per_operation / 1_000_000
        lines.append(
            f"\n{ta.territory} [{path_label}, R{ta.min_relic}+, {gp_m:.0f}M/op]"
        )

        for op in ta.operations:
            if op.is_completable:
                lines.append(f"  Op {op.operation_num}: ✓ Completable")
                if op.low_buffer_units:
                    lines.append("    ⚠ Tight buffer:")
                    for unit in op.low_buffer_units[:3]:
                        deployers = ", ".join(unit.deployable_players)
                        lines.append(
                            "    - "
                            f"{unit.unit_name} ({unit.owners_available}/{unit.slots_needed}, "
                            f"buffer +{unit.buffer})"
                        )
                        lines.append(f"      Deployers: {deployers}")
            else:
                blockers = ", ".join(
                    f"{u.unit_name} ({u.owners_available}/{u.slots_needed})"
                    for u in op.blocking_units[:3]
                )
                lines.append(
                    f"  Op {op.operation_num}: ✗ Missing {op.unfillable_slots} slot(s) — {blockers}"
                )

        completable = ta.completable_count
        total = len(ta.operations)
        gp_earn = ta.max_gp / 1_000_000
        completable_nums = [
            str(op.operation_num) for op in ta.operations if op.is_completable
        ]
        summary = f"  → {completable}/{total} ops completable" f" ({gp_earn:.0f}M GP)"
        if completable_nums:
            summary += f"  [Ops: {', '.join(completable_nums)}]"
        lines.append(summary)

        total_completable += completable
        total_ops += total
        total_gp += ta.max_gp

    lines.append("\n**Summary**")
    lines.append(f"  Completable operations: {total_completable}/{total_ops}")
    lines.append(f"  Estimated GP from completed ops: {total_gp / 1_000_000:.0f}M")

    return render_template("rote_operations_report.md.j2", lines=lines)
