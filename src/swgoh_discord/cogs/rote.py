import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional

from swgoh_helper.app import (
    build_rote_farm_app,
    build_rote_operations_app,
    build_rote_platoon_app,
)
from swgoh_helper.models import VALID_ROTE_OUTPUT_FORMATS
from swgoh_discord.utils import (
    DiscordProgressNotifier,
    log_command,
    run_with_progress,
    safe_defer,
    safe_followup_send,
    safe_send_message,
    split_message,
)

DISCORD_ROTE_OUTPUT_FORMATS = tuple(
    output_format
    for output_format in VALID_ROTE_OUTPUT_FORMATS
    if output_format != "limited"
)


def _parse_planet_identifiers(planets: Optional[str]) -> list[str]:
    """Parse and normalize planet identifiers from Discord command input."""
    if not planets:
        return []

    identifiers = [
        token.strip().upper()
        for token in planets.replace(";", ",").replace(" ", ",").split(",")
        if token.strip()
    ]

    if len(identifiers) > 3:
        raise ValueError("--planets accepts at most 3 identifiers.")

    return identifiers


class RoteCog(commands.Cog):
    def __init__(self, bot: commands.Bot, api_key: str):
        self.bot = bot
        self.api_key = api_key

    @app_commands.command(
        name="rote-platoon",
        description="Analyze guild for RotE platoon requirements",
    )
    @app_commands.describe(
        ally_code="Player ally code (e.g. 123456789)",
        max_phase="Limit analysis to phases up to N (e.g. 4, 3b, 5)",
        refresh="Force fresh data from API (ignore cache)",
        output_format="Output format: all, coverage, gaps, owners, mine, planets",
        planets="Optional list (max 3): DS1,N1,LS1 or LS3B",
        ignored_players="Comma-separated list of player names to exclude",
    )
    async def rote_platoon(
        self,
        interaction: discord.Interaction,
        ally_code: str,
        max_phase: Optional[str] = None,
        refresh: bool = False,
        output_format: Optional[str] = "gaps",
        planets: Optional[str] = None,
        ignored_players: Optional[str] = None,
    ):
        log_command(
            interaction,
            "rote-platoon",
            ally_code=ally_code,
            max_phase=max_phase,
            refresh=refresh,
            output_format=output_format,
            planets=planets,
            ignored_players=ignored_players,
        )
        try:
            if not await safe_defer(interaction, thinking=True):
                return

            if output_format not in DISCORD_ROTE_OUTPUT_FORMATS:
                await safe_followup_send(
                    interaction,
                    "Invalid output format. "
                    f"Expected one of: {', '.join(DISCORD_ROTE_OUTPUT_FORMATS)}",
                )
                return

            try:
                planet_identifiers = _parse_planet_identifiers(planets)
            except ValueError as e:
                await safe_followup_send(interaction, str(e))
                return

            if output_format == "planets" and not planet_identifiers:
                await safe_followup_send(
                    interaction,
                    "--output-format planets requires --planets with 1-3 identifiers.",
                )
                return

            parsed_ignored = None
            if ignored_players:
                parsed_ignored = [
                    p.strip() for p in ignored_players.split(",") if p.strip()
                ]

            notifier = DiscordProgressNotifier()
            app = build_rote_platoon_app(self.api_key, progress=notifier)
            output = await run_with_progress(
                interaction,
                app.analyze_guild,
                ally_code,
                max_phase=max_phase,
                refresh=refresh,
                output_format=output_format,
                ignored_players=parsed_ignored,
                planet_identifiers=planet_identifiers,
                progress=notifier,
            )
            await self._send_output(interaction, output)
        except Exception as e:
            await safe_send_message(interaction, f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="rote-farm",
        description="Personal farm recommendations based on guild needs",
    )
    @app_commands.describe(
        ally_code="Player ally code (e.g. 123456789)",
        max_phase="Limit analysis to phases up to N (e.g. 4, 3b, 5)",
        max_recommendations="Max units to recommend (default 15)",
        include_unowned="Include units you don't own yet",
    )
    async def rote_farm(
        self,
        interaction: discord.Interaction,
        ally_code: str,
        max_phase: Optional[str] = None,
        max_recommendations: int = 15,
        include_unowned: bool = False,
    ):
        log_command(
            interaction,
            "rote-farm",
            ally_code=ally_code,
            max_phase=max_phase,
            max_recommendations=max_recommendations,
            include_unowned=include_unowned,
        )
        try:
            if not await safe_defer(interaction, thinking=True):
                return

            notifier = DiscordProgressNotifier()
            app = build_rote_farm_app(self.api_key, progress=notifier)
            output = await run_with_progress(
                interaction,
                app.recommend_for_player,
                ally_code,
                max_phase=max_phase,
                max_recommendations=max_recommendations,
                include_unowned=include_unowned,
                progress=notifier,
            )
            await self._send_output(interaction, output)
        except Exception as e:
            await safe_send_message(interaction, f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="rote-operations",
        description="Analyze which platoon operations the guild can complete to maximize GP",
    )
    @app_commands.describe(
        ally_code="Player ally code (e.g. 123456789)",
        max_phase="Limit analysis to phases up to N (1-6)",
        refresh="Force fresh data from API (ignore cache)",
        ignored_players="Comma-separated list of player names to exclude",
    )
    async def rote_operations(
        self,
        interaction: discord.Interaction,
        ally_code: str,
        max_phase: Optional[int] = None,
        refresh: bool = False,
        ignored_players: Optional[str] = None,
    ):
        log_command(
            interaction,
            "rote-operations",
            ally_code=ally_code,
            max_phase=max_phase,
            refresh=refresh,
            ignored_players=ignored_players,
        )
        try:
            if not await safe_defer(interaction, thinking=True):
                return

            parsed_ignored = None
            if ignored_players:
                parsed_ignored = [
                    p.strip() for p in ignored_players.split(",") if p.strip()
                ]

            notifier = DiscordProgressNotifier()
            app = build_rote_operations_app(self.api_key, progress=notifier)
            output = await run_with_progress(
                interaction,
                app.analyze_guild,
                ally_code,
                max_phase=max_phase,
                refresh=refresh,
                ignored_players=parsed_ignored,
                progress=notifier,
            )
            await self._send_output(interaction, output)
        except Exception as e:
            await safe_send_message(interaction, f"Error: {e}", ephemeral=True)

    async def _send_output(self, interaction: discord.Interaction, output: str) -> None:
        if not output.strip():
            await safe_followup_send(interaction, "No results found.")
            return
        for chunk in split_message(output):
            sent = await safe_followup_send(interaction, f"```\n{chunk}\n```")
            if not sent:
                return


async def setup(bot: commands.Bot, api_key: str):
    await bot.add_cog(RoteCog(bot, api_key))
