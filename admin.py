# admin.py

import discord
from discord import Interaction, app_commands
from config import GUILD_OBJS, TEAMS_JSON_FILE
from utils import send_system_stats, is_admin, bot_logger

# Global variables
bot = None


# ============ SLASH COMMANDS ============

async def systemstats(interaction: Interaction):
    """Display bot system statistics"""
    await interaction.response.defer(ephemeral=True)
    await send_system_stats(interaction, ephemeral=True)


async def synccommands(interaction: Interaction):
    """Manually sync commands to all guilds"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only administrators can sync commands.",
            ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True)

    try:
        synced_count = 0
        for guild_obj in GUILD_OBJS:
            try:
                synced = await bot.tree.sync(guild=guild_obj)
                synced_count += len(synced)
                bot_logger.info(f"Synced {len(synced)} commands to guild")
            except Exception as e:
                bot_logger.error(f"Error syncing to guild: {e}")

        await interaction.followup.send(
            f"✅ Successfully synced {synced_count} commands across all guilds!",
            ephemeral=True
        )
    except Exception as e:
        bot_logger.error(f"Error in sync: {e}")
        await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)


async def botinfo(interaction: Interaction):
    """Display bot information"""
    embed = discord.Embed(
        title="🤖 Bot Information",
        color=discord.Color.blue()
    )
    embed.add_field(name="Bot Name", value=bot.user.name, inline=True)
    embed.add_field(name="Bot ID", value=bot.user.id, inline=True)
    embed.add_field(name="Latency", value=f"{bot.latency * 1000:.2f}ms", inline=True)
    embed.add_field(name="Guilds", value=len(bot.guilds), inline=True)
    embed.add_field(name="Commands", value=len(bot.tree._get_all_commands()), inline=True)

    await interaction.response.send_message(embed=embed, ephemeral=True)


# ============ INITIALIZATION ============

def init_admin_module(bot_ref):
    """Initialize admin module and register commands"""
    global bot
    bot = bot_ref

    @bot.tree.command(name="systemstats", description="Show bot system statistics", guilds=GUILD_OBJS)
    @is_admin()
    async def _systemstats(interaction: Interaction):
        await systemstats(interaction)

    @bot.tree.command(name="synccommands", description="Sync commands to guilds", guilds=GUILD_OBJS)
    async def _synccommands(interaction: Interaction):
        await synccommands(interaction)

    @bot.tree.command(name="botinfo", description="Display bot information", guilds=GUILD_OBJS)
    async def _botinfo(interaction: Interaction):
        await botinfo(interaction)

    print("✅ Admin commands registered")
