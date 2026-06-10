import discord
from discord import ui, Interaction, TextStyle
from discord.ui import View, Button, Modal, TextInput, Select
from discord import app_commands
import json
import os
from datetime import datetime
from config import GUILD_OBJS, TOURNAMENTS_FILE, MAP_WEEKS_FILE
from utils import bot_logger, load_json, save_json
from data_manager import data_manager

# Global variables
bot = None
tournaments = []

# Local constant matching maps.py
TOURNAMENT_MAPS_FILE = "data/tournamentmaps.json"

async def load_tournaments():
    """Load tournaments from JSON file - NOW USES DATAMANAGER"""
    return await data_manager.get_tournaments()

async def save_tournaments(data):
    """Save tournaments - NOW USES DATAMANAGER"""
    # DataManager handles saving automatically
    # Individual operations should use data_manager methods
    pass

async def update_tournament_references(old_name: str, new_name: str):
    """Update tournament references in mapweeks.json and tournamentmaps.json - NOW USES DATAMANAGER"""
    try:
        # Update mapweeks.json
        mapweeks_data = await data_manager.get_map_weeks()
        changed = False
        for entry in mapweeks_data:
            if entry.get("tournament") == old_name:
                entry["tournament"] = new_name
                changed = True

        if changed:
            await data_manager.save_map_weeks(mapweeks_data)
            bot_logger.info(f"Updated mapweeks.json: {old_name} → {new_name}")

        # Update tournamentmaps.json
        tournamentmaps_data = await data_manager.get_tournament_maps()
        changed_tm = False
        for entry in tournamentmaps_data:
            if entry.get("tournament") == old_name:
                entry["tournament"] = new_name
                changed_tm = True

        if changed_tm:
            await data_manager.save_tournament_maps(tournamentmaps_data)
            bot_logger.info(f"Updated tournamentmaps.json: {old_name} → {new_name}")

    except Exception as e:
        bot_logger.error(f"Error updating tournament references: {e}", exc_info=True)


# ============ MODALS ============

class TournamentEssentialModal(ui.Modal, title="Tournament Essentials"):
    """Step 1: Essential tournament information"""

    def __init__(self, tournament_data=None, is_edit=False):
        super().__init__()
        self.is_edit = is_edit
        self.tournament_data = tournament_data or {}

        # Store old name in memory (NOT in tournament dict)
        self.old_short_name = (tournament_data.get("short_name", "") if tournament_data else "")

        self.shortname = ui.TextInput(
            label="Tournament Short Name",
            max_length=20,
            default=self.tournament_data.get("short_name", ""),
        )

        self.fullname = ui.TextInput(
            label="Tournament Full Name",
            max_length=100,
            default=self.tournament_data.get("full_name", ""),
        )

        self.startdate = ui.TextInput(
            label="Start Date (DD-MM-YYYY)",
            max_length=10,
            default=self.tournament_data.get("start_date", ""),
        )

        self.enddate = ui.TextInput(
            label="End Date (DD-MM-YYYY)",
            max_length=10,
            default=self.tournament_data.get("end_date", ""),
        )

        self.add_item(self.shortname)
        self.add_item(self.fullname)
        self.add_item(self.startdate)
        self.add_item(self.enddate)

    async def on_submit(self, interaction: Interaction):
        try:
            tournaments_data = await load_tournaments()
            shortname = self.shortname.value.strip().upper()

            # Check for duplicates
            if not self.is_edit:
                if any(t["short_name"].upper() == shortname for t in tournaments_data):
                    await interaction.response.send_message(
                        "❌ Tournament with this short name already exists!",
                        ephemeral=True
                    )
                    return
            else:
                # When editing, only reject if changing to a name that exists elsewhere
                if shortname != self.old_short_name and any(
                    t["short_name"].upper() == shortname for t in tournaments_data
                ):
                    await interaction.response.send_message(
                        "❌ Tournament with this short name already exists!",
                        ephemeral=True
                    )
                    return

            # Validate dates
            try:
                if self.startdate.value.strip() and self.enddate.value.strip():
                    start = datetime.strptime(self.startdate.value.strip(), "%d-%m-%Y")
                    end = datetime.strptime(self.enddate.value.strip(), "%d-%m-%Y")
                    if start > end:
                        await interaction.response.send_message(
                            "❌ Start date must be before end date.", ephemeral=True
                        )
                        return
            except ValueError:
                await interaction.response.send_message(
                    "❌ Invalid date format. Use DD-MM-YYYY.", ephemeral=True
                )
                return

            # Build tournament object
            tournament = {
                "short_name": shortname,
                "full_name": self.fullname.value.strip(),
                "start_date": self.startdate.value.strip(),
                "end_date": self.enddate.value.strip(),
                "sections": self.tournament_data.get("sections", []),
                "rules": self.tournament_data.get("rules", ""),
                "logo_url": self.tournament_data.get("logo_url", ""),
                "matches": self.tournament_data.get("matches", []),
            }

            # Continue to Step 2
            class ContinueView(discord.ui.View):
                def __init__(self, tourn, edit_flag, author_id, old_short_name=""):
                    super().__init__(timeout=60)
                    self.tournament = tourn
                    self.edit_flag = edit_flag
                    self.author_id = author_id
                    self.old_short_name = old_short_name

                @discord.ui.button(label="Continue to Optional Info", style=discord.ButtonStyle.primary)
                async def continue_button(self, button_interaction: Interaction, button: Button):
                    if button_interaction.user.id != self.author_id:
                        await button_interaction.response.send_message(
                            "❌ You cannot use this button.", ephemeral=True
                        )
                        return

                    await button_interaction.response.send_modal(
                        TournamentOptionalModal(self.tournament, self.edit_flag, self.old_short_name)
                    )

            await interaction.response.send_message(
                "✅ Step 1 saved. Click below to continue:",
                view=ContinueView(tournament, self.is_edit, interaction.user.id, self.old_short_name),
                ephemeral=True,
            )

        except Exception as e:
            bot_logger.error(f"Error in TournamentEssentialModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


class TournamentOptionalModal(ui.Modal, title="Tournament Optional Info"):
    """Step 2: Optional tournament information"""

    def __init__(self, tournament_data, is_edit=False, old_short_name: str = ""):
        super().__init__()
        self.tournament_data = tournament_data
        self.is_edit = is_edit
        self.old_short_name = old_short_name

        self.rules = ui.TextInput(
            label="Tournament Rules",
            style=TextStyle.paragraph,
            required=False,
            default=tournament_data.get("rules", ""),
            max_length=1024,
        )

        self.logourl = ui.TextInput(
            label="Tournament Logo URL",
            style=TextStyle.short,
            required=False,
            default=tournament_data.get("logo_url", ""),
        )

        # ✅ NEW: Document field
        self.documents = ui.TextInput(
            label="Documents (one per line: Language | Link)",
            style=TextStyle.paragraph,
            required=False,
            placeholder="English | https://example.com/rules.pdf\nSpanish | https://example.com/reglas.pdf",
            default=tournament_data.get("_documents_text", ""),  # ✅ Pre-populate when editing
            max_length=1000,
        )

        self.add_item(self.rules)
        self.add_item(self.logourl)
        self.add_item(self.documents)  # ✅ Add to form

    async def on_submit(self, interaction: Interaction):
        try:
            await interaction.response.defer(ephemeral=True)

            # Build tournament object
            tournament = self.tournament_data.copy()
            tournament["rules"] = self.rules.value.strip()
            tournament["logo_url"] = self.logourl.value.strip()

            # Get old and new short names
            new_short_name = tournament.get("short_name")
            old_short_name = self.old_short_name if self.old_short_name else new_short_name
            name_changed = old_short_name != new_short_name

            # Update references if name changed
            if name_changed and old_short_name:
                await update_tournament_references(old_short_name, new_short_name)

            # ✅ FIXED: Save tournament using data_manager
            if self.is_edit:
                # Editing existing tournament
                success = await data_manager.update_tournament(old_short_name, tournament)
                if not success:
                    await interaction.followup.send("❌ Failed to update tournament", ephemeral=True)
                    return
                bot_logger.info(f"Updated tournament: {new_short_name}")
            else:
                # Creating new tournament
                success = await data_manager.add_tournament(tournament)
                if not success:
                    await interaction.followup.send("❌ Failed to save tournament (duplicate?)", ephemeral=True)
                    return
                bot_logger.info(f"Created tournament: {new_short_name}")

            # ✅ Process and save documents to documents.json
            await self._save_documents(interaction, new_short_name)

            await interaction.followup.send(
                f"✅ Tournament **{tournament['short_name']}** saved successfully!",
                ephemeral=True,
            )

        except Exception as e:
            bot_logger.error(f"Error in TournamentOptionalModal: {e}", exc_info=True)
            try:
                await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)
            except Exception:
                pass

    async def _save_documents(self, interaction: Interaction, tournament_name: str):
        """Parse and save documents to documents.json"""
        if not self.documents.value.strip():
            return  # No documents to save

        try:
            documents_data = await data_manager.get_documents()

            # ✅ If editing, remove old documents for this tournament
            if self.is_edit:
                documents_data = [
                    doc for doc in documents_data
                    if doc.get("tournament", "").upper() != tournament_name.upper()
                ]

            # ✅ Parse new documents
            lines = [line.strip() for line in self.documents.value.split("\n") if line.strip()]
            for line in lines:
                # Expected format: Language | Link
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 2:
                    language = parts[0]
                    link = parts[1]
                    new_doc = {
                        "tournament": tournament_name.upper(),
                        "language": language,
                        "link": link,
                        "added_by": interaction.user.id
                    }
                    await data_manager.add_document(new_doc)
                    bot_logger.info(f"Added document: {tournament_name} - {language}")
                else:
                    bot_logger.warning(f"Invalid document format: {line}")

        except Exception as e:
            bot_logger.error(f"Error saving documents: {e}", exc_info=True)


class AddSectionModal(ui.Modal, title="Add Section"):
    """Add a new section to tournament"""

    def __init__(self, tournament):
        super().__init__()
        self.tournament = tournament

        self.sectionname = ui.TextInput(
            label="Section Name",
            max_length=50,
            placeholder="e.g., Group Stage, Knockout",
        )

        self.add_item(self.sectionname)

    async def on_submit(self, interaction: Interaction):
        try:
            tournaments_data = await load_tournaments()

            t = next(
                (x for x in tournaments_data if x["short_name"] == self.tournament["short_name"]),
                None,
            )

            if not t:
                await interaction.response.send_message("Tournament not found!", ephemeral=True)
                return

            section_name = self.sectionname.value.strip()

            if "sections" not in t:
                t["sections"] = []

            if any(s["name"] == section_name for s in t["sections"]):
                await interaction.response.send_message(
                    "❌ Section with this name already exists!", ephemeral=True
                )
                return

            t["sections"].append({"name": section_name, "weeks": []})

            # ✅ FIXED: Save through DataManager
            success = await data_manager.update_tournament(t["short_name"], t)
            if not success:
                await interaction.response.send_message("❌ Failed to save section", ephemeral=True)
                return

            await interaction.response.send_message(
                f"✅ Section **{section_name}** added!", ephemeral=True
            )

        except Exception as e:
            bot_logger.error(f"Error in AddSectionModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


# ============ VIEWS ============

class SectionManageView(discord.ui.View):
    """View to manage tournament sections"""

    def __init__(self, tournament, author_id):
        super().__init__(timeout=120)
        self.tournament = tournament
        self.author_id = author_id
        self.refresh_buttons()

    def refresh_buttons(self):
        self.clear_items()

        self.add_item(AddSectionButton(self.tournament, self.author_id))

        if self.tournament.get("sections"):
            self.add_item(DeleteSectionDropdown(self.tournament, self.author_id))

    def get_sections_text(self):
        sections = self.tournament.get("sections", [])
        return "\n".join(f"• {sec['name']}" for sec in sections) if sections else "No sections yet."


class AddSectionButton(discord.ui.Button):
    """Button to add a section"""

    def __init__(self, tournament, author_id):
        super().__init__(label="Add Section", style=discord.ButtonStyle.success)
        self.tournament = tournament
        self.author_id = author_id

    async def callback(self, interaction: Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot use this button.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "❌ Only administrators can manage tournament sections.", ephemeral=True
            )
            return

        await interaction.response.send_modal(AddSectionModal(self.tournament))


class ConfirmDeleteSectionView(discord.ui.View):
    """Confirmation dialog for deleting a section"""

    def __init__(self, tournament, section_name, author_id):
        super().__init__(timeout=60)
        self.tournament = tournament
        self.section_name = section_name
        self.author_id = author_id

    @discord.ui.button(label="✅ Confirm Delete", style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot use this button.", ephemeral=True)
            return

        # Perform the deletion
        tournaments_data = await load_tournaments()

        t = next(
            (x for x in tournaments_data if x["short_name"] == self.tournament["short_name"]),
            None,
        )

        if t:
            t["sections"] = [s for s in t.get("sections", []) if s["name"] != self.section_name]

            # ✅ FIXED: Save through DataManager
            success = await data_manager.update_tournament(t["short_name"], t)
            if success:
                self.tournament["sections"] = t["sections"]
                await interaction.response.edit_message(
                    content=f"✅ Section **{self.section_name}** deleted!",
                    view=None,
                )
            else:
                await interaction.response.send_message("❌ Failed to delete section", ephemeral=True)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot use this button.", ephemeral=True)
            return

        await interaction.response.edit_message(
            content="❌ Deletion cancelled.",
            view=None,
        )


class DeleteSectionDropdown(discord.ui.Select):
    """Dropdown to delete a section"""

    def __init__(self, tournament, author_id):
        self.tournament = tournament
        self.author_id = author_id

        options = [
            discord.SelectOption(label=s["name"], value=s["name"])
            for s in tournament.get("sections", [])
        ]

        super().__init__(
            placeholder="Delete a section...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot use this dropdown.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "❌ Only administrators can manage tournament sections.", ephemeral=True
            )
            return

        section_name = self.values[0]

        # Show confirmation dialog instead of deleting immediately
        view = ConfirmDeleteSectionView(self.tournament, section_name, self.author_id)
        await interaction.response.send_message(
            f"⚠️ Are you sure you want to delete section **{section_name}**?\n"
            f"This action cannot be undone.",
            view=view,
            ephemeral=True,
        )


# ============ SLASH COMMANDS ============

async def create_tournament(interaction: Interaction):
    """Create a new tournament (Step 1)"""
    await interaction.response.send_modal(TournamentEssentialModal())


async def edit_tournament(interaction: Interaction, shortname: str):
    """Edit an existing tournament"""
    tournaments_data = await load_tournaments()

    tournament = next(
        (t for t in tournaments_data if t["short_name"].lower() == shortname.lower()),
        None,
    )

    if not tournament:
        await interaction.response.send_message(
            f"❌ Tournament **{shortname}** not found.", ephemeral=True
        )
        return

    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only administrators can edit tournaments.", ephemeral=True
        )
        return

    # ✅ NEW: Fetch existing documents for pre-population
    documents_data = await data_manager.get_documents()
    tournament_docs = [
        doc for doc in documents_data
        if doc.get("tournament", "").upper() == tournament["short_name"].upper()
    ]

    # ✅ Format documents for textarea (Language | Link)
    docs_text = "\n".join(
        f"{doc.get('language', 'Unknown')} | {doc.get('link', '')}"
        for doc in tournament_docs
    )

    # ✅ Store documents text in tournament_data for modal
    tournament["_documents_text"] = docs_text  # Temporary field for editing

    await interaction.response.send_modal(
        TournamentEssentialModal(tournament, is_edit=True)
    )


async def delete_tournament(interaction: Interaction, shortname: str):
    """Delete a tournament"""
    global tournaments

    tournaments_data = await load_tournaments()

    tournament = next(
        (t for t in tournaments_data if t["short_name"].lower() == shortname.lower()),
        None,
    )

    if not tournament:
        await interaction.response.send_message(
            f"❌ Tournament **{shortname}** not found!", ephemeral=True
        )
        return

    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only administrators can edit tournaments.", ephemeral=True
        )
        return

    shortname_to_delete = tournament["short_name"]

    # ✅ FIXED: Delete through DataManager
    success = await data_manager.delete_tournament(shortname_to_delete)
    if not success:
        await interaction.response.send_message("❌ Failed to delete tournament", ephemeral=True)
        return

    tournaments = await load_tournaments()  # Refresh global list
    bot_logger.info(f"Deleted tournament {shortname_to_delete}")

    await interaction.response.send_message(
        f"🗑️ Tournament **{shortname}** deleted!", ephemeral=True
    )


async def view_tournament(interaction: Interaction, shortname: str):
    """View tournament details"""
    tournaments_data = await load_tournaments()

    tournament = next(
        (t for t in tournaments_data if t["short_name"].lower() == shortname.lower()),
        None,
    )

    if not tournament:
        await interaction.response.send_message(
            f"❌ Tournament **{shortname}** not found.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title=f"{tournament['full_name']} ({tournament['short_name']})",
        description="Tournament Information",
        color=0x1E90FF,
    )

    embed.add_field(name="Start Date", value=tournament.get("start_date", "N/A"), inline=True)
    embed.add_field(name="End Date", value=tournament.get("end_date", "N/A"), inline=True)

    sections = tournament.get("sections", [])
    if sections:
        embed.add_field(
            name="Sections",
            value="\n".join(f"• {s['name']}" for s in sections),
            inline=False,
        )

    if tournament.get("rules"):
        embed.add_field(name="Rules", value=tournament["rules"][:1024], inline=False)

    # ✅ NEW: Fetch documents from documents.json via DataManager
    documents_data = await data_manager.get_documents()
    tournament_docs = [
        doc for doc in documents_data
        if doc.get("tournament", "").upper() == tournament["short_name"].upper()
    ]

    if tournament_docs:
        docs_text = "\n".join(
            f"• [{doc.get('language', 'Unknown')}]({doc.get('link', '#')})"
            for doc in tournament_docs
        )
        embed.add_field(name="📄 Documents", value=docs_text, inline=False)

    # Validate logo URL before setting thumbnail
    logourl = tournament.get("logo_url", "")
    if logourl and (logourl.startswith("http://") or logourl.startswith("https://")):
        try:
            embed.set_thumbnail(url=logourl)
        except Exception as e:
            bot_logger.error(f"Invalid logo URL: {logourl} - {e}")

    embed.set_footer(text="Tournament Manager")

    await interaction.response.send_message(embed=embed, ephemeral=True)


async def tournament_section(interaction: Interaction):
    """Manage tournament sections"""
    tournaments_data = await load_tournaments()

    if not tournaments_data:
        await interaction.response.send_message("❌ No tournaments available.", ephemeral=True)
        return

    class TournamentSelectDropdown(discord.ui.Select):
        def __init__(self, tournaments_list):
            self.tournaments_list = tournaments_list

            options = [
                discord.SelectOption(
                    label=t["short_name"],
                    description=t.get("full_name", "No name"),
                    value=t["short_name"],
                )
                for t in tournaments_list
            ]

            super().__init__(
                placeholder="Select a tournament...",
                options=options,
                min_values=1,
                max_values=1,
            )

        async def callback(self, select_interaction: Interaction):
            if select_interaction.user.id != interaction.user.id:
                await select_interaction.response.send_message(
                    "❌ You cannot use this dropdown.", ephemeral=True
                )
                return

            selected = self.values[0]
            tournament = next(
                (t for t in self.tournaments_list if t["short_name"] == selected), None
            )

            sections_text = (
                "\n".join(f"• {s['name']}" for s in tournament.get("sections", []))
                if tournament.get("sections")
                else "No sections yet."
            )

            view = SectionManageView(tournament, select_interaction.user.id)
            await select_interaction.response.edit_message(
                content=f"**Managing sections for {tournament['short_name']}**\n\n{sections_text}",
                view=view,
            )

    view = discord.ui.View()
    view.add_item(TournamentSelectDropdown(tournaments_data))

    await interaction.response.send_message(
        "Select a tournament to manage its sections:",
        view=view,
        ephemeral=True,
    )


# ============ INITIALIZATION ============

def init_tournaments_module(bot_ref, tournaments_ref):
    """
    Called from main.py after bot is created.
    Wires globals and registers all slash commands.
    """
    global bot, tournaments
    bot = bot_ref
    tournaments = tournaments_ref

    # Register commands
    @bot.tree.command(name="createtournament", description="Create a new tournament", guilds=GUILD_OBJS)
    @app_commands.default_permissions(administrator=True)
    async def _create_tournament(interaction: Interaction):
        await create_tournament(interaction)

    @bot.tree.command(name="edittournament", description="Edit a tournament", guilds=GUILD_OBJS)
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(shortname="Tournament short name")
    async def _edit_tournament(interaction: Interaction, shortname: str):
        await edit_tournament(interaction, shortname)

    @bot.tree.command(name="deletetournament", description="Delete a tournament", guilds=GUILD_OBJS)
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(shortname="Tournament short name")
    async def _delete_tournament(interaction: Interaction, shortname: str):
        await delete_tournament(interaction, shortname)

    @bot.tree.command(name="viewtournament", description="View tournament details", guilds=GUILD_OBJS)
    @app_commands.describe(shortname="Tournament short name")
    async def _view_tournament(interaction: Interaction, shortname: str):
        await view_tournament(interaction, shortname)

    @bot.tree.command(name="tournamentsection", description="Manage tournament sections", guilds=GUILD_OBJS)
    @app_commands.default_permissions(administrator=True)
    async def _tournament_section(interaction: Interaction):
        await tournament_section(interaction)

    bot_logger.info("✅ Tournaments commands registered")