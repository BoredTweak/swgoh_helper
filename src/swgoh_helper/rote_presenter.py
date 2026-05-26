"""Presentation layer for ROTE platoon analysis results."""

from collections import defaultdict
from typing import Dict, Optional

from .constants import LIMITED_AVAILABILITY_BASE_THRESHOLD
from .models import CombatType, RotePath, UnitType
from .models.rote import BonusZoneReadiness
from .rote_limited_availability_service import LimitedAvailabilityService
from .rote_coverage import CoverageAnalyzer, RoteConfig
from .rote_gap_analyzer import GapAnalyzer
from .rote_bottleneck_analyzer import BottleneckAnalyzer
from .services.unit_service import UnitService


class RotePresenter:
    """Formats ROTE platoon analysis as markdown for Discord sharing."""

    def format_results(
        self,
        analyzer: CoverageAnalyzer,
        matrix,
        gap_analyzer: GapAnalyzer,
        bottleneck_analyzer: BottleneckAnalyzer,
        output_format: str = "all",
        requester_ally_code: int | None = None,
        bonus_readiness: Optional[Dict[str, BonusZoneReadiness]] = None,
    ) -> str:
        """Generate complete formatted output."""
        lines = [f"**{matrix.guild_name}** ({matrix.member_count} members)"]

        if output_format in {"all", "coverage"}:
            lines.extend(["", "**Coverage**"])
            lines.extend(self._format_coverage(analyzer, bonus_readiness))

        if output_format in {"all", "gaps"}:
            lines.extend(
                self._format_gaps(gap_analyzer, bottleneck_analyzer, bonus_readiness)
            )

        if output_format == "owners":
            lines.extend(self._format_requirement_owners(analyzer))

        if output_format == "mine":
            lines.extend(
                self._format_only_mine_requirements(analyzer, requester_ally_code)
            )

        if output_format == "planets":
            lines.extend(self._format_planet_requirements(analyzer))

        if output_format == "limited":
            lines.extend(
                self._format_limited_availability_owners(analyzer, bottleneck_analyzer)
            )

        return "\n".join(lines)

    def _format_limited_availability_owners(
        self,
        analyzer: CoverageAnalyzer,
        bottleneck_analyzer: BottleneckAnalyzer,
    ) -> list[str]:
        """Format per-member ownership count for limited-availability character requirements."""
        lines = ["", "**Limited Availability by Member**"]
        rare_character_units = [
            unit
            for unit in bottleneck_analyzer.identify_unicorn_units()
            if unit.owner_count > 0 and self._is_character_unit(analyzer, unit.unit_id)
        ]
        if not rare_character_units:
            lines.append("No limited availability character requirements found.")
            return lines

        member_names = self._collect_member_names(analyzer)
        counts_by_member = {name: 0 for name in member_names}

        for unit in rare_character_units:
            for owner_name in set(unit.owner_names):
                if owner_name in counts_by_member:
                    counts_by_member[owner_name] += 1

        sorted_counts = sorted(
            counts_by_member.items(),
            key=lambda item: (-item[1], item[0].casefold()),
        )
        for member_name, count in sorted_counts:
            character_word = "character" if count == 1 else "characters"
            lines.append(
                f"- {member_name}: {count} limited availability {character_word}"
            )

        return lines

    def _format_planet_requirements(self, analyzer: CoverageAnalyzer) -> list[str]:
        """List per-planet unit requirement coverage."""
        lines = ["", "**Planet Requirements**"]
        requirements_by_planet = self._group_requirements_by_territory(analyzer)

        if not requirements_by_planet:
            lines.append("No requirements found for the selected planets.")
            return lines

        for (_, territory), requirements in requirements_by_planet:
            tier = RoteConfig.TERRITORY_TIER.get(territory, "?")
            lines.append(f"T{tier} {territory}:")

            aggregated = self._aggregate_requirements_for_planet(analyzer, requirements)
            for item in aggregated:
                threshold = item["threshold"]
                not_enough = item["guild_has"] < item["need"]
                lines.append(
                    f"- {item['unit_name']} {threshold}: need {item['need']}, guild has {item['guild_has']}"
                    + (" ⚠️" if not_enough else "")
                )
            lines.append("")

        return lines

    def _aggregate_requirements_for_planet(
        self, analyzer: CoverageAnalyzer, requirements
    ) -> list[dict[str, object]]:
        """Aggregate duplicate unit requirements for a single planet."""
        grouped: dict[tuple[str, int, bool], dict[str, object]] = {}
        for requirement in requirements:
            is_ship = self._is_ship_requirement(requirement, analyzer)
            key = (requirement.unit_id, requirement.min_relic, is_ship)

            if key not in grouped:
                grouped[key] = {
                    "unit_name": requirement.unit_name,
                    "need": 0,
                    "guild_has": analyzer.matrix.get_count_at_relic(
                        requirement.unit_id, requirement.min_relic
                    ),
                    "threshold": (
                        f"{requirement.min_relic}*"
                        if is_ship
                        else f"R{requirement.min_relic}"
                    ),
                }

            grouped[key]["need"] = int(grouped[key]["need"]) + requirement.count

        return sorted(
            grouped.values(),
            key=lambda item: (
                item["guild_has"],
                item["unit_name"].casefold(),
                item["threshold"],
            ),
        )

    def _is_character_unit(self, analyzer: CoverageAnalyzer, unit_id: str) -> bool:
        """Check whether a unit is a character in guild coverage data."""
        coverage = analyzer.matrix.get_coverage(unit_id)
        return bool(
            coverage and UnitService.is_character_combat_type(coverage.combat_type)
        )

    def _collect_member_names(self, analyzer: CoverageAnalyzer) -> list[str]:
        """Collect all unique member names represented in the coverage matrix."""
        names: set[str] = set()
        for coverage in analyzer.matrix.units.values():
            for player in coverage.all_players():
                names.add(player.player_name)
        return sorted(names, key=str.casefold)

    def _format_only_mine_requirements(
        self, analyzer: CoverageAnalyzer, requester_ally_code: int | None
    ) -> list[str]:
        """List requirements the requester can cover, grouped by territory."""
        lines = ["", "**Your Planet Coverage**"]
        if requester_ally_code is None:
            lines.append("(requester ally code unavailable)")
            return lines

        territories = self._group_requirements_by_territory(analyzer)
        territory_lines: list[str] = []

        for (_, territory), requirements in territories:
            unique_character_requirement_ids: set[str] = set()
            unique_ship_requirement_ids: set[str] = set()
            for requirement in requirements:
                if self._is_ship_requirement(requirement, analyzer):
                    unique_ship_requirement_ids.add(requirement.unit_id)
                else:
                    unique_character_requirement_ids.add(requirement.unit_id)

            matched_character_unit_ids: set[str] = set()
            matched_ship_unit_ids: set[str] = set()
            matched_requirements: list[tuple[int, int, str, str]] = []
            for requirement in requirements:
                owners = analyzer.matrix.get_players_at_relic(
                    requirement.unit_id, requirement.min_relic
                )
                if not any(owner.ally_code == requester_ally_code for owner in owners):
                    continue

                if self._is_ship_requirement(requirement, analyzer):
                    matched_ship_unit_ids.add(requirement.unit_id)
                else:
                    matched_character_unit_ids.add(requirement.unit_id)

                requester_status = self._format_requester_owned_status(
                    analyzer, requirement.unit_id, requester_ally_code
                )
                line = f"- {requirement.unit_name} {requester_status}"
                owner_count = len(owners)
                callout = self._format_limited_availability_callout(
                    owner_count, requirement.count
                )
                matched_requirements.append(
                    (
                        owner_count,
                        -requirement.count,
                        requirement.unit_name,
                        f"{line}{callout}",
                    )
                )

            matched_requirements.sort(key=lambda row: (row[0], row[1], row[2]))
            matched_lines = [row[3] for row in matched_requirements]

            if not matched_lines:
                continue

            tier = RoteConfig.TERRITORY_TIER.get(territory, "?")
            territory_lines.append(f"T{tier} {territory}:")
            if unique_character_requirement_ids and unique_ship_requirement_ids:
                territory_lines.append(
                    "You own "
                    f"**{len(matched_character_unit_ids)}/{len(unique_character_requirement_ids)}** characters "
                    "and "
                    f"**{len(matched_ship_unit_ids)}/{len(unique_ship_requirement_ids)}** ships "
                    "at the required levels."
                )
            elif unique_character_requirement_ids:
                territory_lines.append(
                    "You own "
                    f"**{len(matched_character_unit_ids)}/{len(unique_character_requirement_ids)}** "
                    "at the required levels."
                )
            elif unique_ship_requirement_ids:
                territory_lines.append(
                    "You own "
                    f"**{len(matched_ship_unit_ids)}/{len(unique_ship_requirement_ids)}** ships "
                    "at the required levels."
                )
            else:
                territory_lines.append("No character requirements on this planet.")
            territory_lines.extend(matched_lines)
            territory_lines.append("")

        if not territory_lines:
            lines.append("You do not currently qualify for any platoon requirements.")
            return lines

        lines.extend(territory_lines)
        return lines

    def _is_ship_requirement(self, requirement, analyzer: CoverageAnalyzer) -> bool:
        """Infer whether a requirement is a ship requirement."""
        if requirement.unit_type == UnitType.SHIP:
            return True

        coverage = analyzer.matrix.get_coverage(requirement.unit_id)
        return bool(coverage and UnitService.is_ship_combat_type(coverage.combat_type))

    def _format_requester_owned_status(
        self, analyzer: CoverageAnalyzer, unit_id: str, requester_ally_code: int
    ) -> str:
        """Format the requester's current ownership status for the unit."""
        coverage = analyzer.matrix.get_coverage(unit_id)
        if coverage and UnitService.is_ship_combat_type(coverage.combat_type):
            return "7*"

        for player in analyzer.matrix.get_all_players(unit_id):
            if player.ally_code != requester_ally_code:
                continue

            if player.relic_tier >= 0:
                return f"R{player.relic_tier}"
            return f"G{player.gear_level} {player.rarity}*"

        return "(owned)"

    def _format_limited_availability_callout(
        self, owner_count: int, slots_needed: int
    ) -> str:
        """Return callout text when owner coverage is limited."""
        if not LimitedAvailabilityService.is_limited(
            owner_count,
            slots_needed,
            LIMITED_AVAILABILITY_BASE_THRESHOLD,
        ):
            return ""

        if owner_count == 1:
            return " **PRIORITY DEPLOY: You are the only player that owns this unit at the required level**"

        player_word = "players"
        verb = "own"
        return (
            " "
            f"**You are one of only {owner_count} {player_word} "
            f"that {verb} this unit at the required level**"
        )

    def _format_coverage(
        self,
        analyzer: CoverageAnalyzer,
        bonus_readiness: Optional[Dict[str, BonusZoneReadiness]] = None,
    ) -> list[str]:
        """Format coverage summary with emoji status."""
        summary = analyzer.get_coverage_summary_by_territory()
        lines = []
        paths = RoteConfig.PATHS

        for i, path in enumerate(paths):
            path_territories = [
                (key, data) for key, data in summary.items() if key[0] == path
            ]
            if not path_territories:
                continue

            for (_, territory), data in sorted(
                path_territories,
                key=lambda x: RoteConfig.TERRITORY_TIER.get(x[0][1], "99"),
            ):
                total = data["total_slots"]
                covered = data["covered_slots"]
                pct = (covered / total * 100) if total > 0 else 0
                tier = RoteConfig.TERRITORY_TIER.get(territory, "?")

                status = "✅" if pct == 100 else ("⚠️" if pct >= 80 else "❌")
                lines.append(f"{status} T{tier} {territory}: {covered}/{total}")

                if bonus_readiness and territory in bonus_readiness:
                    lines.extend(
                        self._format_bonus_zone_status(bonus_readiness[territory])
                    )

            if i < len(paths) - 1:
                lines.append("")

        return lines

    def _format_gaps(
        self,
        gap_analyzer: GapAnalyzer,
        bottleneck_analyzer: BottleneckAnalyzer,
        bonus_readiness: Optional[Dict[str, BonusZoneReadiness]] = None,
    ) -> list[str]:
        """Format all unfillable gaps and limited availability units."""
        lines = ["", "**Gaps**"]

        all_gaps = gap_analyzer.get_all_gaps()
        if not all_gaps:
            lines.append("✅ No gaps")
        else:
            gaps_by_territory = defaultdict(list)
            for gap in all_gaps:
                gaps_by_territory[(gap.path, gap.territory)].append(gap)

            for (path, territory), gaps in sorted(
                gaps_by_territory.items(),
                key=lambda x: (
                    x[0][0].value,
                    RoteConfig.TERRITORY_TIER.get(x[0][1], "99"),
                ),
            ):
                tier = RoteConfig.TERRITORY_TIER.get(territory, "?")
                lines.append(f"T{tier} {territory}:")

                if bonus_readiness and territory in bonus_readiness:
                    lines.extend(
                        self._format_bonus_zone_status(bonus_readiness[territory])
                    )

                for gap in sorted(
                    gaps, key=lambda g: (g.players_available, g.unit_name)
                ):
                    owners = (
                        f" ({', '.join(gap.player_names)})" if gap.player_names else ""
                    )
                    lines.append(
                        f"- {gap.unit_name} R{gap.min_relic}: "
                        f"{gap.players_available}/{gap.slots_needed}{owners}"
                    )
                lines.append("")

        # Limited availability (unicorn) units
        rare_units = [
            u for u in bottleneck_analyzer.identify_unicorn_units() if u.owner_count > 0
        ]
        if rare_units:
            lines.extend(["", "**Limited Availability**"])
            for u in sorted(rare_units, key=lambda x: x.owner_count):
                owners = ", ".join(u.owner_names[:3])
                territories = self._format_slots_per_territory(u.slots_per_territory)
                lines.append(
                    f"- {u.unit_name} R{u.min_relic}: {territories} → {owners}"
                )

        return lines

    def _format_bonus_zone_status(self, readiness: BonusZoneReadiness) -> list[str]:
        """Format bonus zone unlock status as indented lines."""
        if readiness.is_unlockable:
            return [
                f"  🔓 Bonus zone unlocked ({readiness.qualifying_count}/{readiness.threshold} ready)"
            ]

        lines = [
            f"  🔒 Bonus zone locked ({readiness.qualifying_count}/{readiness.threshold} ready)"
        ]
        return lines

    def _format_requirement_owners(self, analyzer: CoverageAnalyzer) -> list[str]:
        """Format platoon requirement owners grouped by territory."""
        lines = ["", "**Requirement Owners**"]
        territories = self._group_requirements_by_territory(analyzer)

        for (path, territory), requirements in territories:
            tier = RoteConfig.TERRITORY_TIER.get(territory, "?")
            lines.append(f"T{tier} {territory}:")
            for requirement in requirements:
                lines.append(self._format_requirement_owner_line(requirement, analyzer))
            lines.append("")

        return lines

    def _group_requirements_by_territory(
        self, analyzer: CoverageAnalyzer
    ) -> list[tuple[tuple[RotePath, str], list]]:
        """Group requirements by path and territory in report order."""
        grouped = defaultdict(list)
        for requirement in analyzer.requirements.requirements:
            grouped[(requirement.path, requirement.territory)].append(requirement)

        return sorted(
            grouped.items(),
            key=lambda item: (
                item[0][0].value,
                RoteConfig.TERRITORY_TIER.get(item[0][1], "99"),
                item[0][1],
            ),
        )

    def _format_requirement_owner_line(
        self, requirement, analyzer: CoverageAnalyzer
    ) -> str:
        """Format a single requirement line with all qualifying owners."""
        players = analyzer.matrix.get_players_at_relic(
            requirement.unit_id, requirement.min_relic
        )
        owner_names = sorted(player.player_name for player in players)
        owners = ", ".join(owner_names) if owner_names else "(none)"
        count_suffix = f" x{requirement.count}" if requirement.count > 1 else ""
        return (
            f"- {requirement.unit_name} R{requirement.min_relic}{count_suffix}: "
            f"{owners}"
        )

    def _format_slots_per_territory(self, slots_per_territory: dict[str, int]) -> str:
        """Format slots per territory with tier prefixes for compact display."""
        formatted = []
        for territory, slots in slots_per_territory.items():
            tier = RoteConfig.TERRITORY_TIER.get(territory, "?")
            formatted.append(f"T{tier} {territory} ×{slots}")
        return ", ".join(formatted)

    def format_personal_farm_report(self, report) -> str:
        """Format personalized farming recommendations for a player."""
        lines = [
            f"**Farm Recommendations for {report.player_name}**",
            f"Guild: {report.guild_name} ({report.guild_member_count} members)",
            "",
        ]

        if report.max_phase:
            lines.append(f"Tiers: 1-{report.max_phase}")
            lines.append("")

        # Summary
        lines.append("**Summary**")
        lines.append(f"- Total platoon gaps: {report.total_gaps}")
        lines.append(f"- Units you can help with: {report.units_player_can_help}")
        lines.append(
            f"- Units you already qualify for: {report.units_player_already_qualifies}"
        )
        lines.append("")

        if not report.recommendations:
            lines.append(
                "✅ No farming recommendations - you already cover all guild needs!"
            )
            return "\n".join(lines)

        # Priority recommendations
        lines.append("**Priority Farming Targets**")
        lines.append("_Sorted by guild need + your progress (best targets first)_")
        lines.append("")

        for rec in report.recommendations:
            # Priority indicator
            if rec.priority_rank <= 3:
                priority = "🔴"  # Top 3 = highest priority
            elif rec.priority_rank <= 7:
                priority = "🟡"  # 4-7 = medium priority
            else:
                priority = "⚪"  # 8+ = lower priority

            # Guild need indicator
            if rec.slots_unfillable > 0:
                need_str = f"❌ {rec.guild_owners}/{rec.slots_needed} ({rec.slots_unfillable} unfilled)"
            elif rec.guild_density < 0.5:
                need_str = f"⚠️ {rec.guild_owners}/{rec.slots_needed}"
            else:
                need_str = f"✅ {rec.guild_owners}/{rec.slots_needed}"

            lines.append(f"{priority} **{rec.unit_name}** → R{rec.required_relic}")
            lines.append(
                f"   Your status: {rec.status_string} | Need: {rec.progress_summary}"
            )
            lines.append(f"   Guild coverage: {need_str}")
            lines.append(f"   Territories: {', '.join(rec.territories)}")
            lines.append("")

        # Already qualified section (collapsed)
        if report.already_qualified:
            lines.append("")
            lines.append("**Already Qualified**")
            # Group by first letter for readability
            qualified_str = ", ".join(sorted(report.already_qualified)[:10])
            if len(report.already_qualified) > 10:
                qualified_str += f" (+{len(report.already_qualified) - 10} more)"
            lines.append(qualified_str)

        return "\n".join(lines)

    def format_planets_roundup(
        self,
        report,
        guild_name: str,
        member_count: int,
    ) -> str:
        """Format multi-planet roundup analysis for single-round completion."""
        lines = [
            f"**{guild_name}** ({member_count} members)",
            "",
            "**Planet Roundup**",
            "",
        ]

        lines.append("")
        lines.extend(self._format_roundup_aggregate_requirements(report))

        for planet_status in report.planet_statuses:
            lines.extend(self._format_roundup_planet_status(planet_status))

        return "\n".join(lines)

    def _format_roundup_aggregate_requirements(self, report) -> list[str]:
        lines = ["**Combined Planet Requirements**"]
        if not report.aggregated_requirements:
            lines.append("No requirements found for selected planets.")
            lines.append("")
            return lines

        operation_limited_names = self._collect_roundup_limited_unit_names(report)

        grouped: dict[str, list] = defaultdict(list)
        for req in report.aggregated_requirements:
            grouped[req.unit_id].append(req)

        grouped_requirements = sorted(
            grouped.values(),
            key=lambda reqs: min(r.can_fill for r in reqs),
        )
        for requirements in grouped_requirements:
            primary = requirements[0]
            ordered_tiers = sorted(
                requirements,
                key=lambda req: req.min_relic,
                reverse=True,
            )
            if any(not req.can_fill for req in ordered_tiers):
                status = "❌"
            elif (
                any(
                    LimitedAvailabilityService.is_limited(
                        req.available,
                        req.needed,
                        LIMITED_AVAILABILITY_BASE_THRESHOLD,
                    )
                    for req in ordered_tiers
                )
                or primary.unit_name in operation_limited_names
            ):
                status = "⚠️"
            else:
                status = "✅"

            tier_details = "; ".join(
                self._format_roundup_tier_detail(req) for req in ordered_tiers
            )
            lines.append(f"{status} {primary.unit_name}: {tier_details}")

        lines.append("")
        return lines

    def _collect_roundup_limited_unit_names(self, report) -> set[str]:
        names: set[str] = set()
        for planet_status in report.planet_statuses:
            for operation in planet_status.operations:
                for limited in operation.limited_units:
                    names.add(limited.unit_name)
        return names

    def _format_roundup_tier_detail(self, req) -> str:
        threshold = f"{req.min_relic}*+" if req.is_ship else f"R{req.min_relic}+"
        if req.shared_available is not None and req.shared_available != req.available:
            return (
                f"{threshold}: need {req.needed}, {req.available} total "
                f"({req.shared_available} allocatable after higher tiers)"
            )
        return f"{threshold}: need {req.needed}, {req.available} available"

    def _format_roundup_planet_status(self, planet_status) -> list[str]:
        lines = [
            f"**T{self._get_tier_for_planet(planet_status.territory)} {planet_status.territory}** (R{planet_status.min_relic})"
        ]
        if planet_status.all_operations_complete:
            lines.append(
                f"✅ All {planet_status.total_operations} operations completable"
            )
        else:
            lines.append(
                f"⚠️ {planet_status.complete_operations}/{planet_status.total_operations} operations completable"
            )

        for op in planet_status.operations:
            lines.extend(self._format_roundup_operation(op))
        lines.append("")
        return lines

    def _format_roundup_operation(self, operation) -> list[str]:
        status = "✅" if operation.is_complete else "❌"
        lines = [
            f"  {status} Op {operation.operation_num}: {operation.fillable_slots}/{operation.total_slots} slots"
        ]
        for blocking in operation.blocking_units:
            lines.append(
                f"     ❌ {blocking.unit_name}: need {blocking.needed}, have {blocking.available} (short {blocking.shortage})"
            )
        for limited in operation.limited_units:
            deployer_preview = ", ".join(limited.deployable_players[:3])
            if len(limited.deployable_players) > 3:
                deployer_preview += f" (+{len(limited.deployable_players) - 3})"
            lines.append(
                f"     ⚠️ {limited.unit_name}: limited (buffer {limited.buffer}, players: {deployer_preview})"
            )
        return lines

    def _get_tier_for_planet(self, territory: str) -> str:
        """Get tier number for a territory."""
        return RoteConfig.TERRITORY_TIER.get(territory, "?")
