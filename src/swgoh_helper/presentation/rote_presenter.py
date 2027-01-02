"""Presentation layer for ROTE platoon analysis results."""

from collections import defaultdict
from typing import Dict, Optional

from ..constants import LIMITED_AVAILABILITY_BASE_THRESHOLD, PATH_TO_PLANET_PREFIX
from ..models import RotePath, UnitType
from ..models.rote import BonusZoneReadiness
from ..analysis.rote.limited_availability_service import LimitedAvailabilityService
from ..analysis.rote.coverage import CoverageAnalyzer, RoteConfig
from ..analysis.rote.gap_analyzer import GapAnalyzer
from ..analysis.rote.bottleneck_analyzer import BottleneckAnalyzer
from ..services.unit_service import UnitService
from .template_renderer import render_template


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
        sections = self._build_result_sections(
            analyzer,
            gap_analyzer,
            bottleneck_analyzer,
            output_format,
            requester_ally_code,
            bonus_readiness,
        )
        return self._render_template(
            "rote_results.md.j2",
            header=f"**{matrix.guild_name}** ({matrix.member_count} members)",
            sections=sections,
        )

    def _build_result_sections(
        self,
        analyzer: CoverageAnalyzer,
        gap_analyzer: GapAnalyzer,
        bottleneck_analyzer: BottleneckAnalyzer,
        output_format: str,
        requester_ally_code: int | None,
        bonus_readiness: Optional[Dict[str, BonusZoneReadiness]],
    ) -> list[list[str]]:
        """Build the selected report sections from analyzer results."""
        sections = []

        if output_format in {"all", "coverage"}:
            sections.append(
                [
                    "",
                    "**Coverage**",
                    *self._format_coverage(analyzer, bonus_readiness),
                ]
            )

        if output_format in {"all", "gaps"}:
            sections.append(
                self._format_gaps(
                    gap_analyzer, bottleneck_analyzer, bonus_readiness
                )
            )

        if output_format == "owners":
            sections.append(self._format_requirement_owners(analyzer))

        if output_format == "mine":
            sections.append(
                self._format_only_mine_requirements(analyzer, requester_ally_code)
            )

        if output_format == "planets":
            sections.append(self._format_planet_requirements(analyzer))

        if output_format == "limited":
            sections.append(
                self._format_limited_availability_owners(
                    analyzer, bottleneck_analyzer
                )
            )

        return sections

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
            lines.append(
                f"{self._format_planet_identifier(requirements[0].path, territory)} "
                f"{territory}:"
            )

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

            territory_lines.append(
                f"{self._format_planet_identifier(requirements[0].path, territory)} "
                f"{territory}:"
            )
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
                status = "✅" if pct == 100 else ("⚠️" if pct >= 80 else "❌")
                lines.append(
                    f"{status} {self._format_planet_identifier(path, territory)} "
                    f"{territory}: {covered}/{total}"
                )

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
                lines.append(
                    f"{self._format_planet_identifier(path, territory)} "
                    f"{territory}:"
                )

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
                territories = self._format_slots_per_territory(
                    u.slots_per_territory, gap_analyzer
                )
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
            lines.append(
                f"{self._format_planet_identifier(path, territory)} "
                f"{territory}:"
            )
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

    def _format_slots_per_territory(
        self, slots_per_territory: dict[str, int], gap_analyzer: GapAnalyzer
    ) -> str:
        """Format slots per territory with planet identifiers for compact display."""
        formatted = []
        for territory, slots in slots_per_territory.items():
            path = next(
                req.path
                for req in gap_analyzer.requirements.requirements
                if req.territory == territory
            )
            formatted.append(
                f"{self._format_planet_identifier(path, territory)} "
                f"{territory} ×{slots}"
            )
        return ", ".join(formatted)

    def _format_planet_identifier(self, path: RotePath, territory: str) -> str:
        """Format a planet's path and phase identifier, such as DS2 or LS3B."""
        prefix = PATH_TO_PLANET_PREFIX[path]
        tier = RoteConfig.TERRITORY_TIER.get(territory, "?").upper()
        return f"{prefix}{tier}"

    def format_personal_farm_report(self, report) -> str:
        """Format personalized farming recommendations for a player."""
        qualified = sorted(report.already_qualified)
        return self._render_template(
            "rote_farm_report.md.j2",
            report=report,
            qualified_preview=", ".join(qualified[:10]),
            qualified_remaining=max(0, len(qualified) - 10),
        )

    def format_planets_roundup(
        self,
        report,
        guild_name: str,
        member_count: int,
    ) -> str:
        """Format multi-planet roundup analysis for single-round completion."""
        return self._render_template(
            "rote_planets_roundup.md.j2",
            header=f"**{guild_name}** ({member_count} members)",
            requirement_groups=self._build_roundup_requirement_groups(report),
            planet_statuses=report.planet_statuses,
            territory_tiers=RoteConfig.TERRITORY_TIER,
            planet_prefixes={
                path.value: prefix for path, prefix in PATH_TO_PLANET_PREFIX.items()
            },
        )

    def _render_template(self, template_name: str, **context) -> str:
        """Render a packaged Markdown template with report data."""
        return render_template(template_name, **context)

    def _build_roundup_requirement_groups(self, report) -> list[dict]:
        operation_limited_names = self._collect_roundup_limited_unit_names(report)
        grouped: dict[str, list] = defaultdict(list)
        for req in report.aggregated_requirements:
            grouped[req.unit_id].append(req)

        grouped_requirements = sorted(
            grouped.values(),
            key=lambda reqs: min(r.can_fill for r in reqs),
        )
        result = []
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
            result.append(
                {
                    "status": status,
                    "unit_name": primary.unit_name,
                    "requirements": ordered_tiers,
                }
            )
        return result

    def _collect_roundup_limited_unit_names(self, report) -> set[str]:
        names: set[str] = set()
        for planet_status in report.planet_statuses:
            for operation in planet_status.operations:
                for limited in operation.limited_units:
                    names.add(limited.unit_name)
        return names
