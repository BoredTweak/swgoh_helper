"""
Presentation layer for displaying kyrotech analysis results.
"""

from typing import List, Tuple, Dict

from ..constants import KYROTECH_SALVAGE_IDS
from ..models import CharacterKyrotechResult


class ResultsPresenter:
    """
    Formats and displays kyrotech analysis results.
    """

    def __init__(self, display_names: Dict[str, str] = None):
        self.display_names = display_names or KYROTECH_SALVAGE_IDS

    def format_results(
        self,
        results: List[Tuple[str, int, Dict[str, int], int]],
        verbose: bool = False,
        total_owned_count: int | None = None,
        total_unowned_count: int = 0,
        total_owned_salvage: int | None = None,
        total_unowned_salvage: int = 0,
    ) -> str:
        """Format owned-only kyrotech results as plain text."""
        if not results:
            return "\nNo characters need kyrotech gear!"

        lines = [
            "",
            "=" * 80,
            "CHARACTERS WITH HIGHEST KYROTECH REQUIREMENTS (RAW SALVAGE)",
            "=" * 80,
        ]
        for rank, (name, current_gear, needs, total) in enumerate(
            results if verbose else results[:10], 1
        ):
            lines.extend([
                f"\n#{rank}. {name} (Currently G{current_gear})",
                f"   Total Kyrotech Salvage: {total}",
                "   Breakdown:",
                *[
                    f"      - {self.display_names.get(salvage_id, salvage_id)}: {count}"
                    for salvage_id, count in sorted(needs.items(), key=lambda item: item[1], reverse=True)
                ],
            ])
        owned_count = total_owned_count if total_owned_count is not None else len(results)
        owned_total = total_owned_salvage if total_owned_salvage is not None else sum(r[3] for r in results)
        lines.extend(self._summary_lines(
            owned_count,
            total_unowned_count,
            owned_total,
            total_unowned_salvage,
        ))
        return "\n".join(lines)

    def _summary_lines(
        self,
        owned_count: int,
        unowned_count: int,
        owned_total: int,
        unowned_total: int,
    ) -> list[str]:
        overall_total = owned_total + unowned_total

        lines = ["\n" + "=" * 80]
        lines.append(f"Total owned characters needing kyros: {owned_count}")
        lines.append(f"Total unowned characters needing kyros: {unowned_count}")
        lines.append(
            f"Total kyrotech salvage needed for owned characters: {owned_total}"
        )
        lines.append(
            f"Total kyrotech salvage needed for unowned characters: {unowned_total}"
        )
        lines.append(f"Total kyrotech salvage needed overall: {overall_total}")
        lines.append("=" * 80)
        return lines

    def format_all_results(
        self, results: List[CharacterKyrotechResult], verbose: bool = False
    ) -> str:
        """Format kyrotech analysis including owned/unowned separation."""
        if not results:
            return "\nNo characters need kyrotech gear!"

        displayed = results if verbose else results[:10]
        shown_ids = {r.base_id for r in displayed}

        owned = [r for r in results if r.is_owned]
        unowned = [r for r in results if not r.is_owned]
        displayed_owned = [r for r in owned if r.base_id in shown_ids]
        displayed_unowned = [r for r in unowned if r.base_id in shown_ids]

        lines = [
            "",
            "=" * 80,
            "CHARACTERS WITH HIGHEST KYROTECH REQUIREMENTS (RAW SALVAGE)",
            "=" * 80,
        ]
        if displayed_owned:
            lines.append("\n--- OWNED CHARACTERS ---")
            for rank, result in enumerate(displayed_owned, 1):
                lines.extend([
                    f"\n#{rank}. {result.name} (Currently G{result.gear_level})",
                    f"   Total Kyrotech Salvage: {result.total_kyrotech}",
                    "   Breakdown:",
                    *[
                        f"      - {self.display_names.get(salvage_id, salvage_id)}: {count}"
                        for salvage_id, count in sorted(
                            result.kyrotech_needs.items(),
                            key=lambda item: item[1],
                            reverse=True,
                        )
                    ],
                ])

        if displayed_unowned:
            lines.append("\n--- NOT OWNED (Full G1-G13 Requirements) ---")
            for rank, result in enumerate(displayed_unowned, 1):
                lines.extend([
                    f"\n#{rank}. {result.name}",
                    f"   Total Kyrotech Salvage: {result.total_kyrotech}",
                    "   Breakdown:",
                    *[
                        f"      - {self.display_names.get(salvage_id, salvage_id)}: {count}"
                        for salvage_id, count in sorted(
                            result.kyrotech_needs.items(),
                            key=lambda item: item[1],
                            reverse=True,
                        )
                    ],
                ])

        lines.extend(self._summary_lines(
            len(owned),
            len(unowned),
            sum(r.total_kyrotech for r in owned),
            sum(r.total_kyrotech for r in unowned),
        ))
        return "\n".join(lines)

