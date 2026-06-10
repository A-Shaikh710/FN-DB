# documents.py

import discord
from discord import ui, Interaction
from discord.ui import View, Button, Modal, TextInput, Select
from discord import app_commands
import json
import os
from config import GUILD_OBJS, DATA_DIR
from utils import bot_logger, load_json, save_json
from data_manager import data_manager

# Global variables
bot = None
documents_data = []
DOCUMENTS_FILE = os.path.join(DATA_DIR, "documents.json")


# ============ FILE OPERATIONS ============

async def load_documents():
    """Load documents from JSON file - NOW USES DATAMANAGER"""
    return await data_manager.get_documents()

async def save_documents(data):
    """Save documents - NOW USES DATAMANAGER"""
    # DataManager handles saving automatically
    pass

# ============ MODALS ============

class AddDocumentModal(ui.Modal, title="Add Tournament Document"):
    """Modal to add a tournament document"""

    def __init__(self, tournaments_list):
        super().__init__()
        self.tournaments_list = tournaments_list
        self.tournament = ui.TextInput(label="Tournament Short Name", max_length=20)
        self.language = ui.TextInput(label="Language (e.g., English, French)", max_length=50)
        self.link = ui.TextInput(label="Document Link (Google Docs, etc.)", max_length=500)
        self.add_item(self.tournament)
        self.add_item(self.language)
        self.add_item(self.link)

    async def on_submit(self, interaction: Interaction):
        try:
            tournament = self.tournament.value.strip().upper()

            # Check if tournament exists
            if not any(t.get("short_name", "").upper() == tournament for t in self.tournaments_list):
                await interaction.response.send_message(
                    f"❌ Tournament {tournament} not found.",
                    ephemeral=True
                )
                return

            new_doc = {
                "tournament": tournament,
                "language": self.language.value.strip(),
                "link": self.link.value.strip(),
                "added_by": interaction.user.id
            }

            # ✅ NEW - Use DataManager
            await data_manager.add_document(new_doc)

            await interaction.response.send_message(
                f"✅ Document for **{tournament}** ({self.language.value}) added!",
                ephemeral=True
            )
        except Exception as e:
            bot_logger.error(f"Error adding document: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


# ============ VIEWS ============

class DocumentsView(discord.ui.View):
    """View to display and manage documents"""

    def __init__(self, author_id: int, tournament: str):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.tournament = tournament

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "❌ You cannot interact with this view.",
                ephemeral=True
            )
            return False
        return True


# ============ SLASH COMMANDS ============

async def add_document(interaction: Interaction, tournaments_list):
    """Add a tournament document"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only administrators can add documents.",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(AddDocumentModal(tournaments_list))


async def list_documents(interaction: Interaction, tournament: str = None):
    """List tournament documents"""
    global documents_data
    documents_data = await load_documents()

    if tournament:
        docs = [d for d in documents_data if d.get("tournament", "").upper() == tournament.upper()]
    else:
        docs = documents_data

    if not docs:
        await interaction.response.send_message(
            "❌ No documents found.",
            ephemeral=True
        )
        return

    embed = discord.Embed(title="📄 Tournament Documents", color=discord.Color.blue())

    for doc in docs:
        embed.add_field(
            name=f"{doc.get('tournament')} - {doc.get('language')}",
            value=f"[Open Document]({doc.get('link')})",
            inline=False
        )

    await interaction.response.send_message(embed=embed, ephemeral=True)


async def delete_document(interaction: Interaction, tournament: str, language: str):
    """Delete a tournament document"""

    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only administrators can delete documents.",
            ephemeral=True
        )
        return

    # ✅ Use DataManager
    success = await data_manager.delete_document(tournament, language)

    if success:
        await interaction.response.send_message(
            f"✅ Document for {tournament} ({language}) deleted!",
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            "❌ Document not found.",
            ephemeral=True
        )

# ============ INITIALIZATION ============

async def init_documents_module(bot_ref, tournaments_ref):
    """Initialize documents module and register commands"""
    global bot, documents_data
    bot = bot_ref

    @bot.tree.command(name="adddocument", description="Add a tournament document", guilds=GUILD_OBJS)
    async def _add_document(interaction: Interaction):
        await add_document(interaction, tournaments_ref)

    @bot.tree.command(name="listdocuments", description="List tournament documents", guilds=GUILD_OBJS)
    @app_commands.describe(tournament="Filter by tournament (optional)")
    async def _list_documents(interaction: Interaction, tournament: str = None):
        await list_documents(interaction, tournament)

    @bot.tree.command(name="deletedocument", description="Delete a tournament document", guilds=GUILD_OBJS)
    @app_commands.describe(
        tournament="Tournament short name",
        language="Document language"
    )
    async def _delete_document(interaction: Interaction, tournament: str, language: str):
        await delete_document(interaction, tournament, language)

    print("✅ Documents commands registered")
