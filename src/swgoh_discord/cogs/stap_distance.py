import discord
from discord import app_commands
from discord.ext import commands

from swgoh_discord.utils import (
    DiscordProgressNotifier,
    log_command,
    run_with_progress,
    safe_defer,
    safe_followup_send,
    safe_send_message,
    split_message,
)
from swgoh_helper.app import build_stap_distance_app


class StapDistanceCog(commands.Cog):
    def __init__(self, bot: commands.Bot, api_key: str):
        self.bot = bot
        self.api_key = api_key

    @app_commands.command(
        name="stap-distance",
        description="Rank guild members by distance to R10 STAP",
    )
    @app_commands.describe(ally_code="Guild member's ally code (e.g. 968379237)")
    async def stap_distance(
        self, interaction: discord.Interaction, ally_code: str
    ) -> None:
        log_command(interaction, "stap-distance", ally_code=ally_code)
        try:
            if not await safe_defer(interaction, thinking=True):
                return
            notifier = DiscordProgressNotifier()
            app = build_stap_distance_app(self.api_key, progress=notifier)
            output = await run_with_progress(
                interaction,
                app.analyze_guild,
                ally_code,
                progress=notifier,
            )
            await self._send_output(interaction, output)
        except Exception as error:
            await safe_send_message(interaction, f"Error: {error}", ephemeral=True)

    async def _send_output(self, interaction: discord.Interaction, output: str) -> None:
        for chunk in split_message(output):
            sent = await safe_followup_send(interaction, f"```\n{chunk}\n```")
            if not sent:
                return


async def setup(bot: commands.Bot, api_key: str) -> None:
    await bot.add_cog(StapDistanceCog(bot, api_key))
