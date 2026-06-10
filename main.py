import discord
from discord.ext import commands
from discord import Interaction
import os
import asyncio
from config import (
    TOKEN, GUILD_OBJS, GUILD_IDS, BOT_MANAGER_ROLE,
    TEAMS_JSON_FILE
)
from utils import bot_logger, load_json
from data_manager import data_manager
from form_manager import form_manager
from command_logger import log_interaction, command_logger, button_logger, modal_logger

# ============ BOT SETUP ============

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

features_loaded = False
bot.data_manager = data_manager
bot.form_manager = form_manager

# Global references to data_manager (for backward compatibility)
teams = []  # Will be updated in on_ready
tournaments = []  # Will be updated in on_ready

# ============ LOAD FEATURES ============

async def load_features():
    """Load all feature modules"""
    print("📦 Loading features...")

    try:
        # Import and initialize teams module
        import teams as teams_module
        teams_module.init_teams_module(bot, teams)
        print("✅ Teams features loaded")

        # Import and initialize tournaments module
        import tournaments as tournaments_module
        tournaments_module.init_tournaments_module(bot, tournaments)
        print("✅ Tournaments features loaded")

        # Import and initialize documents module
        import documents as documents_module
        await documents_module.init_documents_module(bot, tournaments)
        print("✅ Documents features loaded")

        import maps as maps_module
        maps_module.init_maps_module(bot)
        print("✅ Maps features loaded")

        # Import and initialize matches module
        import matches as matches_module
        await matches_module.init_matches_module(bot, tournaments)
        print("✅ Matches features loaded")

        # Import and initialize admin module
        import admin as admin_module
        admin_module.init_admin_module(bot)
        print("✅ Admin features loaded")

        import lineup_presets as presetsmodule
        presetsmodule.init_fleet_presets_module(bot, tournaments)
        print("✅ Fleet presets features loaded")

        from stats import init_stats_module
        await init_stats_module(bot)
        print("✅ Stats features loaded")

    except Exception as e:
        bot_logger.error(f"Failed to load features: {e}", exc_info=True)
        print(f"❌ Error loading features: {e}")

# ============ EVENT HANDLERS ============

@bot.event
async def on_ready():
    """Called when bot is ready"""
    global teams, tournaments, features_loaded

    # ✅ Prevent re-loading features on reconnect
    if features_loaded:
        print("⚠️ Bot reconnected - features already loaded, skipping initialization")
        return

    print("\n" + "=" * 60)
    print("🔄 BOT READY EVENT FIRED")
    print("=" * 60)

    # ✅ Initialize DataManager (thread-safe data access)
    try:
        await data_manager.initialize()
        print("✅ DataManager initialized")
    except Exception as e:
        bot_logger.error(f"❌ Failed to initialize DataManager: {e}", exc_info=True)
        return

    form_manager.start_cleanup()
    print("✅ Form cleanup task started")

    # ✅ Load data from manager and populate global refs (for backward compatibility)
    teams[:] = await data_manager.get_teams()
    tournaments[:] = await data_manager.get_tournaments()

    # ✅ STEP 1: Load all features (registers commands)
    await load_features()

    # ✅ STEP 2: Initialize command visibility system
    try:
        from command_manager import register_command_manager, initialize_command_permissions

        # Register /managecommands
        register_command_manager(bot)
        print("✅ Command manager registered")

        # Initialize visibility system
        await initialize_command_permissions(bot)
        print("✅ Command visibility system active")

    except ImportError:
        bot_logger.warning("Command manager not available")
    except Exception as e:
        bot_logger.error(f"Failed to initialize command manager: {e}", exc_info=True)

    # ✅ Mark features as loaded
    features_loaded = True

    # ✅ STEP 3: Sync commands to Discord
    for guild_obj, guild_id in zip(GUILD_OBJS, GUILD_IDS):
        try:
            synced = await bot.tree.sync(guild=guild_obj)
            print(f"✅ Synced {len(synced)} commands to guild {guild_id}")
        except Exception as e:
            bot_logger.error(f"Failed to sync commands to guild {guild_id}: {e}")
            print(f"❌ Failed to sync to guild {guild_id}: {e}")

    # Register persistent views
    for guild in bot.guilds:
        role = discord.utils.get(guild.roles, name=BOT_MANAGER_ROLE)
        if role:
            print(f"✅ Bot ready in guild: {guild.name}")

    print(f"\n🤖 Logged in as {bot.user} (ID: {bot.user.id})")
    print(f"🎮 Bot is ready to use!\n")
    print("=" * 60 + "\n")


@bot.event
async def on_interaction(interaction: Interaction):
    """
    Log ALL interactions (commands, buttons, modals).
    Automatically routes to the correct log file.
    """
    try:
        log_interaction(interaction)
    except Exception as e:
        command_logger.error(f"Failed to log interaction: {e}")

@bot.event
async def on_command_error(ctx, error):
    """Log command errors"""
    bot_logger.error(f"Command Error in {ctx.command}: {error}", exc_info=True)

@bot.event
async def on_error(event_method, *args, **kwargs):
    """Log event errors"""
    bot_logger.error(f"Error in event {event_method}", exc_info=True)

# ============ GRACEFUL SHUTDOWN ============

async def close_gracefully():
    """Save all data before closing"""
    try:
        bot_logger.info("⏹️ Shutting down gracefully...")
        await data_manager.save_all()
        bot_logger.info("✅ All data saved")
        await form_manager.shutdown()
        bot_logger.info("✅ Form manager shutdown")
    except Exception as e:
        bot_logger.error(f"Error during shutdown: {e}", exc_info=True)
    finally:
        await bot.close()

# ============ RUN BOT ============

async def main():
    """Main function"""
    async with bot:
        await bot.start(TOKEN)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ Bot stopped by user")
        # Try to save data on Ctrl+C
        try:
            asyncio.run(data_manager.save_all())
        except:
            pass
    except Exception as e:
        bot_logger.error(f"Fatal error: {e}", exc_info=True)
        print(f"❌ Fatal error: {e}")