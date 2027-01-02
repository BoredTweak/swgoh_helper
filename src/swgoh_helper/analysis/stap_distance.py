"""Guild member STAP levels."""

import requests

from ..constants import RELIC_STAR_REQUIREMENTS
from ..data_access import SwgohDataService
from ..exceptions import AppExecutionError
from ..models import GuildMember, PlayerResponse
from ..presentation.template_renderer import render_template
from ..services.progress import ProgressNotifier
from .progress_scorer import ProgressScorer
from .rote.proximity_analyzer import load_relic_costs

STAP_BASE_ID = "STAP"
TARGET_RELIC = 10


class GuildStapDistanceApp:
    """Rank guild members by progress toward R10 STAP."""

    def __init__(
        self,
        api_key: str,
        progress: ProgressNotifier | None = None,
        data_service: SwgohDataService | None = None,
    ):
        self.progress = progress or ProgressNotifier()
        self.service = data_service or SwgohDataService(api_key, progress=self.progress)
        self.scorer = ProgressScorer(
            relic_weight=1.0,
            gear_weight=2.0,
            star_weight=5.0,
            relic_star_requirements=RELIC_STAR_REQUIREMENTS,
            relic_costs=load_relic_costs(),
        )

    def analyze_guild(self, ally_code: str) -> str:
        """Return guild members ordered by their distance to R10 STAP."""
        try:
            guild_id, guild_name, member_ally_codes = (
                self.service.get_guild_from_ally_code(ally_code)
            )
            guild = self.service.get_guild(guild_id)
            self.progress.update(f"Loading rosters for {guild_name}...")
            rosters = self.service.get_guild_rosters(
                member_ally_codes, delay_seconds=1.0
            )
            return self._format_guild(guild_name, guild.data.members, rosters)
        except ValueError as error:
            raise AppExecutionError(f"Error: {error}") from error
        except requests.exceptions.RequestException as error:
            raise AppExecutionError(f"Error fetching data: {error}") from error
        except Exception as error:
            raise AppExecutionError(f"Error: {error}") from error

    def _format_guild(
        self,
        guild_name: str,
        members: list[GuildMember],
        rosters: list[PlayerResponse],
    ) -> str:
        rosters_by_code = {roster.data.ally_code: roster for roster in rosters}
        rows = [
            self._member_row(member, rosters_by_code.get(member.ally_code))
            for member in members
        ]
        rows.sort(
            key=lambda row: (
                row[0] is None,
                row[0] or 0,
                row[1]["name"].casefold(),
            )
        )
        return render_template(
            "stap_distance.md.j2",
            rows=[display_row for _, display_row in rows],
        )

    def _member_row(
        self, member: GuildMember, roster: PlayerResponse | None
    ) -> tuple[float | None, dict[str, str]]:
        if roster is None:
            return None, {"name": member.player_name, "status": "Unavailable"}

        stap = next(
            (unit.data for unit in roster.units if unit.data.base_id == STAP_BASE_ID),
            None,
        )
        if stap is None:
            status = "Not unlocked"
            relic_tier, gear_level, rarity = -1, 0, 0
        else:
            relic_tier = stap.relic_tier_or_minus_one
            gear_level, rarity = stap.gear_level, stap.rarity
            status = f"R{relic_tier}" if relic_tier >= 0 else f"G{gear_level} {rarity}*"
        distance = self.scorer.unit_distance(
            relic_tier, gear_level, rarity, TARGET_RELIC
        )
        return distance, {"name": member.player_name, "status": status}
