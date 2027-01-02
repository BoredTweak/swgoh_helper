import os

import discord
from discord import app_commands
from discord.ext import commands
import dotenv

from swgoh_discord.cogs.kyrotech import setup as kyrotech_setup
from swgoh_discord.cogs.rote import setup as rote_setup
from swgoh_discord.cogs.bonus_readiness import setup as bonus_readiness_setup
from swgoh_discord.cogs.journey_guide import setup as journey_guide_setup
from swgoh_discord.cogs.stap_distance import setup as stap_distance_setup
from swgoh_discord.utils import handle_app_command_error


async def _sync_commands() -> None:
    synced = await bot.tree.sync()
    print(f"Synced {len(synced)} slash commands.")


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    return commands.Bot(command_prefix="!", intents=intents)


bot = create_bot()
_cogs_registered = False


@bot.event
async def on_ready():
    global _cogs_registered
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")

    if _cogs_registered:
        print("Reconnected — skipping cog registration.")
        return

    api_key = os.getenv("SWGOH_API_KEY")
    if not api_key:
        print("WARNING: SWGOH_API_KEY not set. Commands will fail.")

    await kyrotech_setup(bot, api_key)
    await rote_setup(bot, api_key)
    await bonus_readiness_setup(bot)
    await journey_guide_setup(bot, api_key)
    await stap_distance_setup(bot, api_key)
    _cogs_registered = True

    await _sync_commands()


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
):
    await handle_app_command_error(interaction, error)


def main():
    dotenv.load_dotenv()

    token = os.getenv("DISCORD_TOKEN")
    if not token:
        print("Error: DISCORD_TOKEN not found in environment variables.")
        print("Add DISCORD_TOKEN to your .env file.")
        raise SystemExit(1)

    bot.run(token)


if __name__ == "__main__":
    main()
