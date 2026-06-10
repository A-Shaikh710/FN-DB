import discord
from discord import ui, Interaction, app_commands
from discord.ui import View, Button, Modal, TextInput, Select
import json
import os
from datetime import datetime
from typing import Optional
from config import GUILD_OBJS, DATA_DIR, TOURNAMENTS_FILE, BOT_MANAGER_ROLE
from utils import bot_logger, load_json, save_json
from data_manager import data_manager
from command_manager import check_dropdown_enabled

# Global variables
bot = None
matches_data = []

MATCHES_FILE = os.path.join(DATA_DIR, "matches.json")
MAP_WEEKS_FILE = os.path.join(DATA_DIR, "mapweeks.json")
TOURNAMENT_MAPS_FILE = os.path.join(DATA_DIR, "tournamentmaps.json")
TEAMS_FILE = os.path.join(DATA_DIR, "teams.json")


# ============ FILE OPERATIONS ============

async def load_matches():
    """Load matches from JSON file - NOW USES DATAMANAGER"""
    return await data_manager.get_matches()

async def save_matches(data):
    """Save matches to JSON file - NOW USES DATAMANAGER"""
    # DataManager handles saving automatically
    # This function kept for compatibility but does nothing
    # Individual match operations should use data_manager.add_match(), etc.
    pass

def load_tournaments():
    """Load tournaments from JSON file"""
    try:
        with open(TOURNAMENTS_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return []
            return json.loads(content)
    except FileNotFoundError:
        bot_logger.warning(f"Tournaments file not found")
        return []
    except json.JSONDecodeError:
        bot_logger.error("tournaments.json is corrupted")
        return []

async def load_mapweeks():
    """Load map weeks data - NOW USES DATAMANAGER"""
    return await data_manager.get_map_weeks()

async def load_tournament_maps():
    """Load tournament maps - NOW USES DATAMANAGER"""
    return await data_manager.get_tournament_maps()

async def load_teams():
    """Load teams - NOW USES DATAMANAGER"""
    return await data_manager.get_teams()

def get_next_match_id():
    """Get next match ID"""
    if not matches_data:
        return 1
    return max(m.get("id", 0) for m in matches_data) + 1


async def get_tournament_weeks(tournament_short_name: str) -> list:
    """Get all weeks for a tournament"""
    mapweeks = await load_mapweeks()
    for entry in mapweeks:
        if entry.get("tournament") == tournament_short_name:
            weeks = []
            for section in entry.get("sections", []):
                for week in section.get("weeks", []):
                    weeks.append(week.get("label", ""))
            return weeks
    return []


async def get_maps_for_week(tournament_short_name: str, week_label: str) -> list:
    """Get all maps for a specific week"""
    mapweeks = await load_mapweeks()
    for entry in mapweeks:
        if entry.get("tournament") == tournament_short_name:
            for section in entry.get("sections", []):
                for week in section.get("weeks", []):
                    if week.get("label") == week_label:
                        return week.get("maps", [])
    return []


async def get_tournament_maps(tournament_short_name: str) -> list:
    """Get all maps in pool for a tournament"""
    tournament_maps = await load_tournament_maps()
    for entry in tournament_maps:
        if entry.get("tournament") == tournament_short_name:
            return entry.get("maps", [])
    return []


# ============ MODALS ============

class TeamSearchModal(ui.Modal, title="Search for Team"):
    """Modal to search for team by name"""

    def __init__(self, callback_func):
        super().__init__()
        self.callback_func = callback_func
        self.search_input = ui.TextInput(label="Team name or callsign", placeholder="Type to search...", max_length=100)
        self.add_item(self.search_input)

    async def on_submit(self, interaction: Interaction):
        query = self.search_input.value.strip().upper()
        teams = await load_teams()
        matches = [t for t in teams if query in t.get("callsign", "").upper() or query in t.get("name", "").upper()]
        if not matches:
            await interaction.response.send_message(f"❌ No teams found matching '{query}'", ephemeral=True)
            return
        if len(matches) == 1:
            await self.callback_func(interaction, matches[0].get("callsign", "").upper())
        else:
            await interaction.response.defer()
            await self.callback_func(interaction, matches)


class ResultRecorderModal(ui.Modal, title="Record Match Result"):
    """Modal to record match result and winner"""

    def __init__(self, match_id: int, team1: str, team2: str):
        super().__init__()
        self.match_id = match_id
        self.team1 = team1
        self.team2 = team2
        self.winner = ui.TextInput(label=f"Winner (Enter: {team1} or {team2})", max_length=50)
        self.score = ui.TextInput(label="Score (e.g., 5-3)", max_length=20, required=False)
        self.add_item(self.winner)
        self.add_item(self.score)

    async def on_submit(self, interaction: Interaction):
        global matches_data
        try:
            winner = self.winner.value.strip().upper()
            score = self.score.value.strip() if self.score.value else ""
            if winner not in [self.team1.upper(), self.team2.upper()]:
                await interaction.response.send_message(f"❌ Winner must be {self.team1} or {self.team2}",
                                                        ephemeral=True)
                return
            match = next((m for m in matches_data if m.get("id") == self.match_id), None)
            if not match:
                await interaction.response.send_message("Match not found", ephemeral=True)
                return
            match["winner"] = winner
            match["score"] = score
            match["status"] = "Completed"
            match["date_completed"] = datetime.utcnow().isoformat()
            save_matches(matches_data)
            await interaction.response.send_message(
                f"✅ Match result recorded: **{match['team1']}** vs **{match['team2']}**\nWinner: **{winner}** | Score: {score or 'TBD'}",
                ephemeral=True)
        except Exception as e:
            bot_logger.error(f"Error recording result: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


class EditMatchModal(ui.Modal, title="Edit Match"):
    """Modal to edit match details"""

    def __init__(self, match_id: int, match_data: dict):
        super().__init__()
        self.match_id = match_id
        self.match_data = match_data
        self.week = ui.TextInput(label="Week", default=match_data.get("week", ""), max_length=50, required=False)
        self.map_name = ui.TextInput(label="Map", default=match_data.get("map", ""), max_length=100, required=False)
        self.notes = ui.TextInput(label="Notes", default=match_data.get("notes", ""), max_length=500, required=False,
                                  style=discord.TextStyle.paragraph)
        self.add_item(self.week)
        self.add_item(self.map_name)
        self.add_item(self.notes)

    async def on_submit(self, interaction: Interaction):
        global matches_data
        try:
            match = next((m for m in matches_data if m.get("id") == self.match_id), None)
            if not match:
                await interaction.response.send_message("Match not found", ephemeral=True)
                return
            match["week"] = self.week.value.strip() or match.get("week", "")
            match["map"] = self.map_name.value.strip() or match.get("map", "")
            match["notes"] = self.notes.value.strip() if self.notes.value else ""
            save_matches(matches_data)
            await interaction.response.send_message(f"✅ Match #{self.match_id} updated", ephemeral=True)
        except Exception as e:
            bot_logger.error(f"Error editing match: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


class BulkScheduleModal(ui.Modal, title="Bulk Schedule Matches"):
    """Modal to schedule multiple matches at once"""

    def __init__(self):
        super().__init__()
        self.bulk_input = ui.TextInput(label="Matches (one per line: TOURNAMENT TEAM1 TEAM2 WEEK MAP)",
                                       placeholder="OC5 TEAMA TEAMB Week 1 Ocean\nOC5 TEAMC TEAMD Week 1 Arctic",
                                       style=discord.TextStyle.paragraph, max_length=2000)
        self.add_item(self.bulk_input)

    async def on_submit(self, interaction: Interaction):
        global matches_data
        try:
            lines = [l.strip() for l in self.bulk_input.value.split("\n") if l.strip()]
            tournaments = await load_tournaments()
            successful = 0
            failed = []
            for line in lines:
                try:
                    parts = [p.strip() for p in line.split()]
                    if len(parts) < 3:
                        failed.append(f"{line} → missing required fields")
                        continue
                    tournament, team1, team2 = parts[0], parts[1], parts[2]
                    week = parts[3] if len(parts) > 3 else ""
                    map_name = parts[4] if len(parts) > 4 else ""
                    if not any(t.get("short_name", "").upper() == tournament.upper() for t in tournaments):
                        failed.append(f"{line} → tournament not found")
                        continue
                    new_match = {
                        "tournament": tournament.upper(),
                        "team1": team1.upper(),
                        "team2": team2.upper(),
                        "week": week,
                        "maps": [map_name] if map_name else [],
                        "status": "Pending",
                        "winner": None,
                        "score": None,
                        "date_scheduled": datetime.utcnow().isoformat(),
                        "date_completed": None,
                        "notes": ""
                    }

                    await data_manager.add_match(new_match)
                    successful += 1

                except Exception as e:
                    failed.append(f"{line} → error: {str(e)}")
            embed = discord.Embed(title="Bulk Schedule Results", color=discord.Color.blue())
            embed.add_field(name="Scheduled", value=f"{successful} matches", inline=False)
            if failed:
                fail_text = "\n".join(failed[:5])
                if len(failed) > 5:
                    fail_text += f"\n... and {len(failed) - 5} more"
                embed.add_field(name="Failed", value=fail_text, inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            bot_logger.error(f"Error bulk scheduling: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


# ============ VIEWS ============

class ConfirmDeleteMatchView(discord.ui.View):
    """Confirmation view for deleting a match"""

    def __init__(self, match_id: int, author_id: int):
        super().__init__(timeout=60)
        self.match_id = match_id
        self.author_id = author_id

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You can't use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="✅ Confirm Delete", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: Interaction, button: discord.ui.Button):
        try:
            # ✅ Use DataManager
            success = await data_manager.delete_match(self.match_id)

            if success:
                await interaction.response.edit_message(
                    content="Match deleted successfully",
                    embed=None,
                    view=None
                )
            else:
                await interaction.response.edit_message(
                    content="Match not found",
                    embed=None,
                    view=None
                )
        except Exception as e:
            bot_logger.error(f"Error deleting match: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Deletion cancelled", embed=None, view=None)


class MatchActionView(discord.ui.View):
    """View with match management buttons"""

    def __init__(self, match_id: int, author_id: int):
        super().__init__(timeout=300)
        self.match_id = match_id
        self.author_id = author_id

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You can't use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="✏️ Edit", style=discord.ButtonStyle.secondary)
    async def edit_button(self, interaction: Interaction, button: discord.ui.Button):
        global matches_data
        match = next((m for m in matches_data if m.get("id") == self.match_id), None)
        if match:
            await interaction.response.send_modal(EditMatchModal(self.match_id, match))

    @discord.ui.button(label="📝 Record Result", style=discord.ButtonStyle.success)
    async def result_button(self, interaction: Interaction, button: discord.ui.Button):
        global matches_data
        match = next((m for m in matches_data if m.get("id") == self.match_id), None)
        if match:
            await interaction.response.send_modal(ResultRecorderModal(self.match_id, match["team1"], match["team2"]))

    @discord.ui.button(label="🗑️ Delete", style=discord.ButtonStyle.danger)
    async def delete_button(self, interaction: Interaction, button: discord.ui.Button):
        global matches_data
        match = next((m for m in matches_data if m.get("id") == self.match_id), None)
        if not match:
            await interaction.response.send_message("Match not found", ephemeral=True)
            return
        embed = discord.Embed(title="⚠️ Confirm Delete",
                              description=f"**{match['team1']}** vs **{match['team2']}**\n\nAre you sure? This cannot be undone.",
                              color=discord.Color.red())
        await interaction.response.send_message(embed=embed, view=ConfirmDeleteMatchView(self.match_id, self.author_id),
                                                ephemeral=True)


class MatchListView(discord.ui.View):
    """View for match list pagination"""

    def __init__(self, author_id: int, matches_list: list, per_page: int = 5):
        super().__init__(timeout=300)
        self.author_id = author_id
        self.matches_list = matches_list
        self.page = 0
        self.per_page = per_page

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You can't use this button.", ephemeral=True)
            return False
        return True

    def get_embed(self):
        start = self.page * self.per_page
        end = start + self.per_page
        page_matches = self.matches_list[start:end]
        embed = discord.Embed(title="Scheduled Matches", color=discord.Color.purple())
        if not page_matches:
            embed.description = "No matches found."
        else:
            for match in page_matches:
                status_emoji = "✅" if match.get("status") == "Completed" else "⏳"
                winner = match.get("winner", "TBD")
                score = match.get("score", "TBD") if match.get("score") else "TBD"
                maps = ", ".join(match.get("maps", [])) if match.get("maps") else "TBD"
                embed.add_field(name=f"{status_emoji} Match #{match['id']} | {match['tournament']}",
                                value=f"**{match['team1']}** vs **{match['team2']}**\nWeek: {match.get('week', 'TBD')} | Map: {maps}\nResult: {winner} ({score})",
                                inline=False)
        total_pages = max(1, (len(self.matches_list) - 1) // self.per_page + 1)
        embed.set_footer(text=f"Page {self.page + 1}/{total_pages}")
        return embed

    @discord.ui.button(label="◀️ Prev", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: Interaction, button: discord.ui.Button):
        if self.page > 0:
            self.page -= 1
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="Next ▶️", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: Interaction, button: discord.ui.Button):
        max_page = max(0, (len(self.matches_list) - 1) // self.per_page)
        if self.page < max_page:
            self.page += 1
        await interaction.response.edit_message(embed=self.get_embed(), view=self)


# ============ ACTION DROPDOWN & VIEW ============

import traceback
import time


# ============ DEBUGGER VERSION OF MatchActionSelect ============

class MatchActionSelect(discord.ui.Select):
    """Primary dropdown to choose match action - WITH DEBUGGING"""

    def __init__(self):
        options = [
            discord.SelectOption(label="Schedule Match", value="schedule", emoji="📅",
                                 description="Start guided match scheduling"),
            discord.SelectOption(label="List Matches", value="list", emoji="📋",
                                 description="View all matches with filters"),
            discord.SelectOption(label="Find Match", value="find", emoji="🔍", description="Search by match ID"),
            discord.SelectOption(label="Edit Match", value="edit", emoji="✏️", description="Modify existing match"),
            discord.SelectOption(label="Record Result", value="record", emoji="📝",
                                 description="Log match winner & score"),
            discord.SelectOption(label="Cancel Match", value="cancel", emoji="❌", description="Soft delete a match"),
            discord.SelectOption(label="Delete Match", value="delete", emoji="🗑️",
                                 description="Permanently remove match"),
            discord.SelectOption(label="Bulk Schedule", value="bulk", emoji="📥", description="Import multiple matches"),
        ]
        super().__init__(placeholder="Choose a match action...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: Interaction):
        start_time = time.time()
        action = self.values[0]

        if not await check_dropdown_enabled(interaction, "matches", action):
            return

        bot_logger.info(f"========== MATCH ACTION SELECTED ==========")
        bot_logger.info(f"User: {interaction.user} (ID: {interaction.user.id})")
        bot_logger.info(f"Action: {action}")
        bot_logger.info(f"Guild: {interaction.guild.name if interaction.guild else 'DM'}")
        bot_logger.info(f"Timestamp: {datetime.utcnow().isoformat()}")

        try:
            # Permission check helpers
            def is_admin_only() -> bool:
                result = interaction.user.guild_permissions.administrator
                bot_logger.info(f"Admin check: {result}")
                return result

            def is_admin_or_manager() -> bool:
                if interaction.user.guild_permissions.administrator:
                    bot_logger.info(f"User is admin")
                    return True
                has_role = any(r.name == BOT_MANAGER_ROLE for r in interaction.user.roles)
                bot_logger.info(f"Bot Manager role check: {has_role}")
                return has_role

            # Route based on action
            if action == "schedule":
                bot_logger.info("Route: Schedule Match")
                if not is_admin_or_manager():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message(
                        "❌ Only administrators or Bot Manager can schedule matches.", ephemeral=True)
                    return

                bot_logger.info("Starting step1_select_tournament...")
                await step1_select_tournament(interaction, interaction.user.id, {})
                bot_logger.info("step1_select_tournament completed")

            elif action == "list":
                bot_logger.info("Route: List Matches (public)")
                await show_list_filters(interaction)
                bot_logger.info("show_list_filters completed")

            elif action == "find":
                bot_logger.info("Route: Find Match (public)")
                await show_find_modal(interaction)
                bot_logger.info("show_find_modal completed")

            elif action == "edit":
                bot_logger.info("Route: Edit Match")
                if not is_admin_or_manager():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message("❌ Admins or Bot Manager only.", ephemeral=True)
                    return
                await show_find_modal(interaction, action="edit")
                bot_logger.info("show_find_modal(edit) completed")

            elif action == "record":
                bot_logger.info("Route: Record Result")
                if not is_admin_or_manager():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message("❌ Admins or Bot Manager only.", ephemeral=True)
                    return
                await show_find_modal(interaction, action="record")
                bot_logger.info("show_find_modal(record) completed")

            elif action == "cancel":
                bot_logger.info("Route: Cancel Match")
                if not is_admin_or_manager():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message("❌ Admins or Bot Manager only.", ephemeral=True)
                    return
                await show_find_modal(interaction, action="cancel")
                bot_logger.info("show_find_modal(cancel) completed")

            elif action == "delete":
                bot_logger.info("Route: Delete Match (admin only)")
                if not is_admin_only():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message("❌ Only administrators can permanently delete matches.",
                                                            ephemeral=True)
                    return
                await show_find_modal(interaction, action="delete")
                bot_logger.info("show_find_modal(delete) completed")

            elif action == "bulk":
                bot_logger.info("Route: Bulk Schedule")
                if not is_admin_or_manager():
                    bot_logger.warning(f"Permission denied for user {interaction.user.id}")
                    await interaction.response.send_message("❌ Admins or Bot Manager only.", ephemeral=True)
                    return
                await interaction.response.send_modal(BulkScheduleModal())
                bot_logger.info("BulkScheduleModal sent")

            else:
                bot_logger.error(f"Unknown action: {action}")
                await interaction.response.send_message(f"❌ Unknown action: {action}", ephemeral=True)

            elapsed = time.time() - start_time
            bot_logger.info(f"========== ACTION COMPLETED in {elapsed:.2f}s ==========")

        except Exception as e:
            elapsed = time.time() - start_time
            bot_logger.error(f"========== ERROR IN MATCH ACTION ==========")
            bot_logger.error(f"Action: {action}")
            bot_logger.error(f"User: {interaction.user.id}")
            bot_logger.error(f"Error: {e}")
            bot_logger.error(f"Traceback:\n{traceback.format_exc()}")
            bot_logger.error(f"Elapsed time: {elapsed:.2f}s")
            bot_logger.error(f"==========================================")

            # Try to respond if not already responded
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(f"❌ Error: {str(e)}\n\nCheck bot logs for details.",
                                                            ephemeral=True)
                else:
                    await interaction.followup.send(f"❌ Error: {str(e)}\n\nCheck bot logs for details.", ephemeral=True)
            except Exception as followup_error:
                bot_logger.error(f"Failed to send error message: {followup_error}")


class MatchActionMainView(discord.ui.View):
    """View wrapping MatchActionSelect dropdown"""

    def __init__(self):
        super().__init__(timeout=60)
        self.add_item(MatchActionSelect())


# ============ HELPER FUNCTIONS FOR ACTION DROPDOWN ============

async def show_list_filters(interaction: Interaction):
    """Show filter options for listing matches"""
    global matches_data
    matches_data = await load_matches()

    if not matches_data:
        await interaction.response.send_message("❌ No matches found.", ephemeral=True)
        return

    view = MatchListView(interaction.user.id, matches_data)
    await interaction.response.send_message(embed=view.get_embed(), view=view, ephemeral=True)


class FindMatchModal(ui.Modal, title="Find Match by ID"):
    """Modal to find a match by ID"""

    def __init__(self, action: str = "view"):
        super().__init__()
        self.action = action
        self.match_id_input = ui.TextInput(label="Match ID", placeholder="Enter match ID...", max_length=10)
        self.add_item(self.match_id_input)

    async def on_submit(self, interaction: Interaction):
        try:
            match_id = int(self.match_id_input.value.strip())
        except ValueError:
            await interaction.response.send_message("❌ Invalid match ID. Must be a number.", ephemeral=True)
            return

        global matches_data
        match = next((m for m in matches_data if m.get("id") == match_id), None)

        if not match:
            valid_ids = [m["id"] for m in matches_data[-5:]] if matches_data else []
            await interaction.response.send_message(
                f"❌ Match {match_id} not found. Recent IDs: {', '.join(map(str, valid_ids)) if valid_ids else 'None'}",
                ephemeral=True)
            return

        if self.action == "view":
            await show_match_details(interaction, match)
        elif self.action == "edit":
            await interaction.response.send_modal(EditMatchModal(match_id, match))
        elif self.action == "record":
            await interaction.response.send_modal(ResultRecorderModal(match_id, match["team1"], match["team2"]))
        elif self.action == "cancel":
            await show_cancel_reason(interaction, match_id, match)
        elif self.action == "delete":
            await show_delete_confirmation(interaction, match_id, match)


async def show_find_modal(interaction: Interaction, action: str = "view"):
    """Show modal to find a match"""
    await interaction.response.send_modal(FindMatchModal(action))


async def show_match_details(interaction: Interaction, match: dict):
    """Display match details"""
    status_emoji = "✅" if match.get("status") == "Completed" else "⏳"
    maps_str = ", ".join(match.get("maps", [])) if match.get("maps") else "TBD"

    embed = discord.Embed(
        title=f"{status_emoji} Match #{match['id']}",
        color=discord.Color.green() if match.get("status") == "Completed" else discord.Color.yellow()
    )
    embed.add_field(name="Matchup", value=f"**{match['team1']}** vs **{match['team2']}**", inline=False)
    embed.add_field(name="Tournament", value=match['tournament'], inline=True)
    embed.add_field(name="Week", value=match.get('week', 'TBD'), inline=True)
    embed.add_field(name="Maps", value=maps_str, inline=False)
    embed.add_field(name="Status", value=match.get('status', 'Pending'), inline=True)
    embed.add_field(name="Winner", value=match.get('winner', 'TBD'), inline=True)
    embed.add_field(name="Score", value=match.get('score', 'TBD'), inline=True)

    view = MatchActionView(match['id'], interaction.user.id)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def show_cancel_reason(interaction: Interaction, match_id: int, match: dict):
    """Modal to get cancellation reason"""

    class CancelReasonModal(ui.Modal, title="Cancel Match"):
        def __init__(self):
            super().__init__()
            self.reason = ui.TextInput(label="Reason for cancellation", placeholder="Enter reason...", max_length=200,
                                       required=False)
            self.add_item(self.reason)

        async def on_submit(self, modal_interaction: Interaction):
            global matches_data
            reason = self.reason.value.strip() if self.reason.value else "No reason provided"
            match["status"] = "Cancelled"
            save_matches(matches_data)

            embed = discord.Embed(title="❌ Match Cancelled", color=discord.Color.red())
            embed.add_field(name="Match", value=f"**{match['team1']}** vs **{match['team2']}**", inline=False)
            embed.add_field(name="Reason", value=reason, inline=False)
            await modal_interaction.response.send_message(embed=embed, ephemeral=True)

    await interaction.response.send_modal(CancelReasonModal())


async def show_delete_confirmation(interaction: Interaction, match_id: int, match: dict):
    """Show delete confirmation"""
    embed = discord.Embed(
        title="⚠️ Confirm Delete",
        description=f"**{match['team1']}** vs **{match['team2']}**\n\nAre you sure? This cannot be undone.",
        color=discord.Color.red()
    )
    await interaction.response.send_message(embed=embed, view=ConfirmDeleteMatchView(match_id, interaction.user.id),
                                            ephemeral=True)


# ============ MATCH FLOW STEPS ============

async def step1_select_tournament(interaction: Interaction, author_id: int, match_data: dict):
    """Step 1: Select tournament"""

    async def tournament_callback(inter: Interaction, tournament: str):
        match_data["tournament"] = tournament
        await step2_select_team1(inter, author_id, match_data)

    tournaments = load_tournaments()
    options = [discord.SelectOption(label=t.get("short_name", "Unknown"), description=t.get("full_name", "No name"),
                                    value=t.get("short_name", "")) for t in tournaments]

    class TournamentSelect(discord.ui.Select):
        async def callback(self, inter: Interaction):
            await tournament_callback(inter, self.values[0])

    view = discord.ui.View()
    if options:
        view.add_item(TournamentSelect(options=options, placeholder="Select a tournament..."))
    await interaction.response.send_message("**Step 1/5** - Select a tournament:", view=view, ephemeral=True)


async def step2_select_team1(interaction: Interaction, author_id: int, match_data: dict):
    """Step 2: Select Team 1"""

    async def team1_callback(inter: Interaction, team_or_list):
        if isinstance(team_or_list, list):
            options = [discord.SelectOption(label=t.get("callsign", "?"), value=t.get("callsign", "")) for t in
                       team_or_list]

            class TeamSelect(discord.ui.Select):
                async def callback(self, inter: Interaction):
                    match_data["team1"] = self.values[0]
                    await step3_select_team2(inter, author_id, match_data)

            view = discord.ui.View()
            view.add_item(TeamSelect(options=options, placeholder="Select Team 1..."))
            await inter.followup.send("Multiple teams found. Select one:", view=view, ephemeral=True)
        else:
            match_data["team1"] = team_or_list
            await step3_select_team2(inter, author_id, match_data)

    teams = await load_teams()
    options = [discord.SelectOption(label=t.get("callsign", "?"), value=t.get("callsign", "")) for t in teams]
    if len(options) > 25:
        options = options[:24]
        options.append(discord.SelectOption(label="Search for team...", value="SEARCH"))

    class TeamSelect(discord.ui.Select):
        async def callback(self, inter: Interaction):
            if self.values[0] == "SEARCH":
                await inter.response.send_modal(TeamSearchModal(team1_callback))
            else:
                await team1_callback(inter, self.values[0])

    view = discord.ui.View()
    view.add_item(TeamSelect(options=options, placeholder="Select Team 1..."))
    await interaction.response.send_message("**Step 2/5** - Select Team 1:", view=view, ephemeral=True)


async def step3_select_team2(interaction: Interaction, author_id: int, match_data: dict):
    """Step 3: Select Team 2"""

    async def team2_callback(inter: Interaction, team_or_list):
        if isinstance(team_or_list, list):
            options = [discord.SelectOption(label=t.get("callsign", "?"), value=t.get("callsign", "")) for t in
                       team_or_list if t.get("callsign", "") != match_data.get("team1")]

            class TeamSelect(discord.ui.Select):
                async def callback(self, inter: Interaction):
                    match_data["team2"] = self.values[0]
                    await step4_select_week(inter, author_id, match_data)

            view = discord.ui.View()
            view.add_item(TeamSelect(options=options, placeholder="Select Team 2..."))
            await inter.followup.send("Multiple teams found. Select one:", view=view, ephemeral=True)
        else:
            match_data["team2"] = team_or_list
            await step4_select_week(inter, author_id, match_data)

    teams = await load_teams()
    options = [discord.SelectOption(label=t.get("callsign", "?"), value=t.get("callsign", "")) for t in teams if
               t.get("callsign", "") != match_data.get("team1")]
    if len(options) > 25:
        options = options[:24]
        options.append(discord.SelectOption(label="Search for team...", value="SEARCH"))

    class TeamSelect(discord.ui.Select):
        async def callback(self, inter: Interaction):
            if self.values[0] == "SEARCH":
                await inter.response.send_modal(TeamSearchModal(team2_callback))
            else:
                await team2_callback(inter, self.values[0])

    view = discord.ui.View()
    view.add_item(TeamSelect(options=options, placeholder="Select Team 2..."))
    await interaction.response.send_message("**Step 3/5** - Select Team 2:", view=view, ephemeral=True)


async def step4_select_week(interaction: Interaction, author_id: int, match_data: dict):
    """Step 4: Select Week (optional)"""

    async def week_callback(inter: Interaction, week: str):
        if week != "SKIP":
            match_data["week"] = week
            maps = get_maps_for_week(match_data.get("tournament"), week)
            match_data["maps"] = maps
            if maps:
                await step5_confirm_maps(inter, author_id, match_data)
            else:
                await step5_select_map(inter, author_id, match_data)
        else:
            await step5_select_map(inter, author_id, match_data)

    weeks = get_tournament_weeks(match_data.get("tournament", ""))
    options = [discord.SelectOption(label=w, value=w) for w in weeks]
    options.insert(0, discord.SelectOption(label="Skip (optional)", value="SKIP"))

    class WeekSelect(discord.ui.Select):
        async def callback(self, inter: Interaction):
            await week_callback(inter, self.values[0])

    view = discord.ui.View()
    view.add_item(WeekSelect(options=options, placeholder="Select week (optional)..."))
    await interaction.response.send_message("**Step 4/5** - Select week (optional) or skip to manually select maps:",
                                            view=view, ephemeral=True)


async def step5_select_map(interaction: Interaction, author_id: int, match_data: dict):
    """Step 5: Select Map (optional)"""

    async def map_callback(inter: Interaction, map_name: str):
        if map_name != "SKIP":
            match_data["map"] = map_name
        await create_match(inter, match_data)

    maps = get_tournament_maps(match_data.get("tournament", ""))
    options = [discord.SelectOption(label=m, value=m) for m in maps]
    options.insert(0, discord.SelectOption(label="Skip (optional)", value="SKIP"))

    class MapSelect(discord.ui.Select):
        async def callback(self, inter: Interaction):
            await map_callback(inter, self.values[0])

    view = discord.ui.View()
    view.add_item(MapSelect(options=options, placeholder="Select map (optional)..."))
    await interaction.response.send_message("**Step 5/5** - Select map (optional) or skip to finish:", view=view,
                                            ephemeral=True)


async def step5_confirm_maps(interaction: Interaction, author_id: int, match_data: dict):
    """Confirm auto-assigned maps"""
    maps = match_data.get("maps", [])
    maps_str = ", ".join(maps) if maps else "None"

    async def confirm_callback(inter: Interaction):
        await create_match(inter, match_data)

    class ConfirmView(discord.ui.View):
        @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.success)
        async def confirm(self, inter: Interaction, button: discord.ui.Button):
            await confirm_callback(inter)

        @discord.ui.button(label="❌ Change Maps", style=discord.ButtonStyle.secondary)
        async def change(self, inter: Interaction, button: discord.ui.Button):
            await step5_select_map(inter, author_id, match_data)

    embed = discord.Embed(title="Confirm Maps",
                          description=f"Auto-assigned maps for Week {match_data.get('week')}:\n{maps_str}",
                          color=discord.Color.blue())
    await interaction.response.send_message(embed=embed, view=ConfirmView(), ephemeral=True)


async def create_match(interaction: Interaction, match_data: dict):
    """Create the match"""
    global matches_data
    try:
        new_match = {
            "id": get_next_match_id(),
            "tournament": match_data.get("tournament", ""),
            "team1": match_data.get("team1", ""),
            "team2": match_data.get("team2", ""),
            "week": match_data.get("week", ""),
            "map": match_data.get("map", ""),
            "maps": match_data.get("maps", []),
            "status": "Pending",
            "winner": None,
            "score": None,
            "date_scheduled": datetime.utcnow().isoformat(),
            "date_completed": None,
            "notes": ""
        }
        matches_data.append(new_match)
        save_matches(matches_data)
        embed = discord.Embed(title="✅ Match Scheduled",
                              description=f"**{new_match['team1']}** vs **{new_match['team2']}**",
                              color=discord.Color.green())
        embed.add_field(name="Tournament", value=new_match['tournament'], inline=True)
        embed.add_field(name="Week", value=new_match.get('week', 'TBD'), inline=True)
        embed.add_field(name="Map", value=new_match.get('map', 'TBD'), inline=True)
        embed.add_field(name="Match ID", value=str(new_match['id']), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception as e:
        bot_logger.error(f"Error creating match: {e}")
        await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)


# ============ SLASH COMMANDS ============

async def init_matches_module(bot_ref, tournaments_ref):
    """Initialize matches module and register commands"""
    global bot, matches_data
    bot = bot_ref
    matches_data = await load_matches()

    @bot.tree.command(name="matches", description="Manage matches - schedule, list, edit, record results, and more",
                      guilds=GUILD_OBJS)
    async def matches_command(interaction: Interaction):
        """Single command entry point with action dropdown"""
        view = MatchActionMainView()
        await interaction.response.send_message("Choose a match action:", view=view, ephemeral=True)

    bot_logger.info("✅ Matches command registered")