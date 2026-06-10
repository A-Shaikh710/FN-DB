# teams.py
import discord
from discord import ui, Interaction, TextStyle
from discord.ui import View, Select, Button, Modal, TextInput
from discord import app_commands
import os
import json
import csv
from PIL import Image, ImageDraw, ImageFont
import io
from datetime import datetime
import requests

from config import (
    BOT_MANAGER_ROLE, TEAMS_FILE, TEAMS_JSON_FILE,
    TEAMS_CSV_FIELDS, GUILD_OBJS, TEMPLATE_PATH, FONT_DIR)

from utils import (
    load_csv_with_normalized_headers, load_json, save_json,
    normalize_key, format_points, can_manage_team, is_admin,
    bot_logger, save_csv, send_progress, save_teams_csv, check_admin)

bot = None
teams = None

# Flexible CSV header mapping for /importteamscsv
HEADER_MAPPING = {
    # name
    "team name": "name",
    "name": "name",
    "team": "name",

    # callsign
    "tag": "callsign",
    "team tag": "callsign",
    "callsign": "callsign",
    "team callsign": "callsign",

    # region
    "region": "region",
    "server": "region",

    # points / elo
    "elo": "points",
    "elo score": "points",
    "elo rating": "points",
    "points": "points",
    "score": "points",
}

def map_csv_headers(fieldnames):
    """
    Map raw CSV header names to internal keys: name, callsign, region, points.
    Uses normalize_key from utils.py for case/space-insensitive matching.
    """
    mapped = {}
    if not fieldnames:
        return mapped

    for original in fieldnames:
        key = normalize_key(str(original))
        if key in HEADER_MAPPING:
            mapped[original] = HEADER_MAPPING[key]

    return mapped

def get_mapped_value(row, header_map, target_key, default=None):
    """
    Given a DictReader row, a header_map (original -> normalized),
    and a desired target_key ('name', 'callsign', 'region', 'points'),
    return the first matching column's value.
    """
    for original, mapped_to in header_map.items():
        if mapped_to == target_key:
            value = row.get(original)
            if isinstance(value, str):
                return value.strip()
            return value
    return default

# ==============================
# TEAMS FUNCTIONALITY
# ==============================

# Add Team
class TeamModalStep1(discord.ui.Modal, title="Add New Team (Step 1 of 2)"):
    def __init__(self, author_id: int):
        super().__init__()
        self.author_id = author_id

        self.callsign = discord.ui.TextInput(label="Team Callsign", max_length=50)
        self.name = discord.ui.TextInput(label="Team Name", max_length=100)
        self.region = discord.ui.TextInput(label="Team Region", max_length=100)
        self.points = discord.ui.TextInput(label="Points", required=False)
        self.logo_url = discord.ui.TextInput(label="Logo URL (optional)", required=False)

        self.add_item(self.callsign)
        self.add_item(self.name)
        self.add_item(self.region)
        self.add_item(self.points)
        self.add_item(self.logo_url)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot submit this form.", ephemeral=True)
            return

        # ✅ NEW: Use FormManager instead of bot.partial_team_data
        form_data = {
            "callsign": self.callsign.value.strip(),
            "name": self.name.value.strip(),
            "region": self.region.value.strip(),
            "points": self.points.value.strip() if self.points.value else "0",
            "logo_url": self.logo_url.value.strip() if self.logo_url.value else None,
        }
        interaction.client.form_manager.start_form(interaction.user.id, form_data)

        # Show continuation button for Step 2
        class ContinueView(discord.ui.View):
            def __init__(self, author_id):
                super().__init__(timeout=60)
                self.author_id = author_id

            @discord.ui.button(label="Continue to Step 2", style=discord.ButtonStyle.primary)
            async def continue_button(self, interaction2: discord.Interaction, button: discord.ui.Button):
                if interaction2.user.id != self.author_id:
                    await interaction2.response.send_message("❌ You cannot continue this form.", ephemeral=True)
                    return
                await interaction2.response.send_modal(TeamModalStep2(self.author_id))

        await interaction.response.send_message(
            "✅ Step 1 saved. Click below to continue:",
            view=ContinueView(self.author_id),
            ephemeral=True
        )


class TeamModalStep2(discord.ui.Modal, title="Add New Team (Step 2 of 2)"):
    def __init__(self, author_id: int):
        super().__init__()
        self.author_id = author_id

        self.leader = discord.ui.TextInput(label="Team Leader", max_length=50)
        self.team_rep = discord.ui.TextInput(label="Team Representative", max_length=50)
        self.ban_rep = discord.ui.TextInput(label="Ban Representative", max_length=50)

        self.add_item(self.leader)
        self.add_item(self.team_rep)
        self.add_item(self.ban_rep)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot submit this form.", ephemeral=True)
            return

        try:
            # ✅ Get form data
            base_data = interaction.client.form_manager.complete_form(interaction.user.id)
            if not base_data:
                await interaction.response.send_message(
                    "❌ Step 1 data expired or missing. Please start over.",
                    ephemeral=True
                )
                return

            # ✅ Validate required fields exist
            required_fields = ["callsign", "name", "region", "points"]
            for field in required_fields:
                if field not in base_data or not str(base_data[field]).strip():
                    await interaction.response.send_message(
                        f"❌ {field.title()} cannot be empty.",
                        ephemeral=True
                    )
                    return

            # ✅ Validate points is a number
            try:
                points_value = float(base_data["points"])
                if points_value < 0:
                    await interaction.response.send_message(
                        "❌ Points cannot be negative.",
                        ephemeral=True
                    )
                    return
                if points_value > 10000:
                    await interaction.response.send_message(
                        "❌ Points value seems unreasonably high (max 10000).",
                        ephemeral=True
                    )
                    return
            except ValueError:
                await interaction.response.send_message(
                    "❌ Points must be a valid number (e.g., 100, 50.5).",
                    ephemeral=True
                )
                return

            # ✅ Normalize values
            callsign = base_data["callsign"].strip()
            name = base_data["name"].strip()
            region = base_data["region"].strip()

            # ✅ Validate lengths
            if len(callsign) < 2 or len(callsign) > 20:
                await interaction.response.send_message(
                    "❌ Callsign must be between 2 and 20 characters.",
                    ephemeral=True
                )
                return

            if len(name) < 2 or len(name) > 100:
                await interaction.response.send_message(
                    "❌ Team name must be between 2 and 100 characters.",
                    ephemeral=True
                )
                return

            # ✅ Duplicate check using DataManager
            existing_team = await interaction.client.data_manager.find_team(callsign=callsign)
            if existing_team:
                await interaction.response.send_message(
                    f"❌ A team with callsign '{callsign}' already exists.",
                    ephemeral=True
                )
                return

            existing_team = await interaction.client.data_manager.find_team(name=name)
            if existing_team:
                await interaction.response.send_message(
                    f"❌ A team with name '{name}' already exists.",
                    ephemeral=True
                )
                return

            # ✅ Get leader, team_rep, ban_rep values
            leader = self.leader.value.strip() if self.leader.value else None
            team_rep = self.team_rep.value.strip() if self.team_rep.value else None
            ban_rep = self.ban_rep.value.strip() if self.ban_rep.value else None

            # ✅ Build team object
            team = {
                "callsign": callsign,
                "name": name,
                "region": region,
                "leader": leader,
                "team_rep": team_rep,
                "ban_rep": ban_rep,
                "points": points_value,
                "logo_url": base_data.get("logo_url") or None,
                "owner_id": str(interaction.user.id),
            }

            # ✅ Add team using DataManager (thread-safe)
            success = await interaction.client.data_manager.add_team(team)
            if not success:
                await interaction.response.send_message(
                    "❌ Failed to add team (possible duplicate). Please try again.",
                    ephemeral=True
                )
                return

            # ✅ Success response
            await interaction.response.send_message(
                f"✅ Team **{team['name']}** (`{team['callsign']}`) added with {team['points']} points!",
                ephemeral=True
            )

        except Exception as e:
            bot_logger.error(f"Error in TeamModalStep2.on_submit: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ An unexpected error occurred. Admin has been notified.",
                    ephemeral=True
                )
            except:
                pass

# Edit Team
class EditTeamModalStep1(discord.ui.Modal, title="Edit Team (Step 1 of 2)"):
    def __init__(self, author_id: int, team: dict):
        super().__init__()
        self.author_id = author_id
        self.team = team

        self.callsign = discord.ui.TextInput(
            label="Team Callsign",
            max_length=50,
            default=team["callsign"]
        )
        self.name = discord.ui.TextInput(
            label="Team Name",
            max_length=100,
            default=team["name"]
        )
        self.region = discord.ui.TextInput(
            label="Team Region",
            max_length=100,
            default=team["region"]
        )
        self.points = discord.ui.TextInput(
            label="Points",
            default=str(team["points"]),
            required=False
        )
        self.logo_url = discord.ui.TextInput(
            label="Logo URL (optional)",
            required=False,
            default=team.get("logo_url") or ""
        )

        self.add_item(self.callsign)
        self.add_item(self.name)
        self.add_item(self.region)
        self.add_item(self.points)
        self.add_item(self.logo_url)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot submit this form.", ephemeral=True)
            return

        # Normalize input values
        new_callsign = normalize_key(self.callsign.value)
        new_name = normalize_key(self.name.value)

        # Duplicate protection (ignore the team being edited)
        if any(
                t is not self.team and (
                        normalize_key(t.get("callsign")) == new_callsign or
                        normalize_key(t.get("name")) == new_name
                )
                for t in teams
        ):
            await interaction.response.send_message(
                "❌ Another team already uses this callsign or name.", ephemeral=True
            )
            return

        edit_data = {
            "callsign": self.callsign.value.strip(),
            "name": self.name.value.strip(),
            "region": self.region.value.strip(),
            "points": self.points.value.strip(),
            "logo_url": self.logo_url.value.strip() if self.logo_url.value else None,
            "team": self.team  # keep reference for later update
        }
        interaction.client.form_manager.start_form(interaction.user.id, edit_data)

        # Continue to Step 2 modal
        class ContinueView(discord.ui.View):
            def __init__(self, author_id, team):
                super().__init__(timeout=60)
                self.author_id = author_id
                self.team = team

            @discord.ui.button(label="Continue to Step 2", style=discord.ButtonStyle.primary)
            async def continue_button(self, interaction2: discord.Interaction, button: discord.ui.Button):
                if interaction2.user.id != self.author_id:
                    await interaction2.response.send_message("❌ You cannot continue this form.", ephemeral=True)
                    return
                await interaction2.response.send_modal(EditTeamModalStep2(self.author_id, self.team))

        await interaction.response.send_message(
            "✅ Step 1 edits saved. Click below to continue:",
            view=ContinueView(self.author_id, self.team),
            ephemeral=True
        )


class EditTeamModalStep2(discord.ui.Modal, title="Edit Team (Step 2 of 2)"):
    def __init__(self, author_id: int, team: dict):
        super().__init__()
        self.author_id = author_id
        self.team = team

        self.leader = discord.ui.TextInput(
            label="Team Leader",
            max_length=50,
            default=team.get("leader", "")
        )
        self.team_rep = discord.ui.TextInput(
            label="Team Representative",
            max_length=50,
            default=team.get("team_rep", "")
        )
        self.ban_rep = discord.ui.TextInput(
            label="Ban Representative",
            max_length=50,
            default=team.get("ban_rep", "")
        )

        self.add_item(self.leader)
        self.add_item(self.team_rep)
        self.add_item(self.ban_rep)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:  # ✅ FIXED: was self.authorid
            await interaction.response.send_message("❌ You cannot submit this form.", ephemeral=True)
            return

        base_data = interaction.client.form_manager.complete_form(interaction.user.id)  # ✅ FIXED: was basedata
        if not base_data:
            await interaction.response.send_message("❌ Step 1 data missing. Please try again.", ephemeral=True)
            return

        try:
            points_value = float(base_data['points'].strip())
        except (ValueError, TypeError):
            await interaction.response.send_message("❌ Points must be a valid number.", ephemeral=True)
            return

        # ✅ Build updated data with correct snake_case naming
        updated_data = {
            'callsign': base_data['callsign'].strip(),
            'name': base_data['name'].strip(),
            'region': base_data['region'].strip(),
            'points': points_value,
            'logo_url': base_data.get('logo_url', '').strip() if base_data.get('logo_url') else None,  # ✅ FIXED
            'leader': self.leader.value.strip() if self.leader.value else None,
            'team_rep': self.team_rep.value.strip() if self.team_rep.value else None,  # ✅ FIXED
            'ban_rep': self.ban_rep.value.strip() if self.ban_rep.value else None,  # ✅ FIXED
        }

        # ✅ Update using DataManager (automatically saves JSON)
        success = await interaction.client.data_manager.update_team(
            self.team.get('callsign'),
            updated_data
        )

        if success:
            await interaction.response.send_message(
                f"✅ Team **{updated_data['name']}** ({updated_data['callsign']}) has been updated!",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "❌ Failed to update team.",
                ephemeral=True
            )


class BulkTeamImportModal(Modal, title="Bulk Import Teams"):
    """Modal to bulk import teams"""

    def __init__(self):
        super().__init__()
        self.teams_input = TextInput(
            label="Teams (Format: Callsign : Name : Region : Leader)",
            placeholder="TFN : The Fleet Navy : NA : Admiral Smith\nBSF : Black Sea Fleet : EU : Captain Jones",
            style=TextStyle.paragraph,
            max_length=4000
        )
        self.add_item(self.teams_input)

    async def on_submit(self, interaction: Interaction):
        try:
            lines = [line.strip() for line in self.teams_input.value.split('\n') if line.strip()]
            successful_imports = 0
            failed_imports = []
            duplicate_teams = []

            for line in lines:
                try:
                    if ':' not in line:
                        failed_imports.append(f"❌ {line} (missing colon separator)")
                        continue

                    parts = [p.strip() for p in line.split(':')]

                    if len(parts) < 3:
                        failed_imports.append(f"❌ {line} (need at least Callsign:Name:Region)")
                        continue

                    callsign = parts[0]
                    name = parts[1]
                    region = parts[2]
                    leader = parts[3] if len(parts) > 3 else None
                    team_rep = parts[4] if len(parts) > 4 else None
                    ban_rep = parts[5] if len(parts) > 5 else None
                    points_str = parts[6] if len(parts) > 6 else "0"
                    logo_url = parts[7] if len(parts) > 7 else None

                    if not callsign or not name or not region:
                        failed_imports.append(f"❌ {line} (callsign, name, or region is empty)")
                        continue

                    # ✅ Check for duplicates using data_manager
                    existing_by_callsign = await interaction.client.data_manager.find_team(callsign=callsign)
                    existing_by_name = await interaction.client.data_manager.find_team(name=name)

                    if existing_by_callsign or existing_by_name:
                        duplicate_teams.append(f"⚠️ {callsign} - {name} (already exists)")
                        continue

                    # Parse points
                    try:
                        points = float(points_str)
                    except ValueError:
                        points = 0.0

                    # ✅ Create team object with snake_case naming
                    team = {
                        "callsign": callsign,
                        "name": name,
                        "region": region,
                        "leader": leader,
                        "team_rep": team_rep,  # ✅ FIXED: snake_case
                        "ban_rep": ban_rep,  # ✅ FIXED: snake_case
                        "points": points,
                        "logo_url": logo_url,  # ✅ FIXED: snake_case
                        "owner_id": str(interaction.user.id)  # ✅ FIXED: snake_case
                    }

                    # ✅ Add using data_manager (automatically saves to JSON)
                    success = await interaction.client.data_manager.add_team(team)
                    if success:
                        successful_imports += 1
                    else:
                        failed_imports.append(f"❌ {line} (database error)")

                except Exception as e:
                    failed_imports.append(f"❌ {line} (error: {str(e)})")

            # Build result embed
            embed = discord.Embed(
                title="🎯 Bulk Team Import Results",
                color=discord.Color.blue()
            )

            embed.add_field(
                name="✅ Successful Imports",
                value=f"{successful_imports} teams added",
                inline=False
            )

            if duplicate_teams:
                embed.add_field(
                    name="⚠️ Duplicates Skipped",
                    value="\n".join(duplicate_teams[:10]) + (
                        f"\n... and {len(duplicate_teams) - 10} more" if len(duplicate_teams) > 10 else ""),
                    inline=False
                )

            if failed_imports:
                embed.add_field(
                    name="❌ Failed Imports",
                    value="\n".join(failed_imports[:10]) + (
                        f"\n... and {len(failed_imports) - 10} more" if len(failed_imports) > 10 else ""),
                    inline=False
                )

            # ✅ Get updated count from data_manager
            teams_list = await interaction.client.data_manager.get_teams()
            embed.set_footer(text=f"Total teams now: {len(teams_list)}")

            await interaction.response.send_message(embed=embed, ephemeral=False)
            bot_logger.info(
                f"Bulk team import: {successful_imports} added, {len(duplicate_teams)} duplicates, {len(failed_imports)} failed")

        except Exception as e:
            bot_logger.error(f"Error in bulk team import: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


class TeamActiveTimesModal(ui.Modal, title="Set Team Active Times"):
    def __init__(self, author_id: int, team: dict):
        super().__init__()
        self.author_id = author_id
        self.team = team

        # Pre-fill active times if exist
        active_times_default = ""
        if team.get("active_times"):
            try:
                start_ts, end_ts = team["active_times"].split("-")
                import datetime
                start_dt = datetime.datetime.fromtimestamp(int(start_ts))
                end_dt = datetime.datetime.fromtimestamp(int(end_ts))
                active_times_default = f"{start_dt.hour:02d}:{start_dt.minute:02d}-{end_dt.hour:02d}:{end_dt.minute:02d}"
            except Exception:
                active_times_default = team["active_times"]

        self.active_times = ui.TextInput(
            label="Active Times (HH:MM-HH:MM, e.g., 14:00-22:00)",
            placeholder="14:00-22:00",
            default=active_times_default,
            required=False
        )
        self.add_item(self.active_times)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ You cannot submit this form.", ephemeral=True)
            return

        if not can_manage_team(interaction, self.team):
            await interaction.response.send_message("❌ You don't have permission to edit this team.", ephemeral=True)
            return

        times_str = self.active_times.value.strip()
        if times_str:
            try:
                from datetime import datetime
                parts = times_str.split("-")
                if len(parts) != 2:
                    raise ValueError("Invalid format")
                start_time = datetime.strptime(parts[0].strip(), "%H:%M")
                end_time = datetime.strptime(parts[1].strip(), "%H:%M")

                # Convert back to timestamps (using same date for storage)
                start_ts = int(start_time.timestamp())
                end_ts = int(end_time.timestamp())

                active_times_value = f"{start_ts}-{end_ts}"
            except ValueError:
                await interaction.response.send_message("❌ Invalid time format. Use HH:MM-HH:MM", ephemeral=True)
                return
        else:
            active_times_value = ""

        # ✅ Update using data_manager (automatically saves to JSON)
        await interaction.client.data_manager.update_team(
            self.team.get('callsign'),
            {"active_times": active_times_value}
        )

        await interaction.response.send_message(
            f"✅ Active times updated for **{self.team['name']}**!",
            ephemeral=True)

class SearchTeamModal(ui.Modal, title="Search Teams"):
    """Search by team name, callsign, or rank."""

    def __init__(self, view):
        super().__init__()
        self.view = view

        self.query = ui.TextInput(
            label="Search: name, callsign, or rank",  # 32 chars - FIXED!
            placeholder="e.g., 'test' or '1' or '2-8'",
            required=True,
            max_length=100,
        )
        self.add_item(self.query)

    async def on_submit(self, interaction: Interaction):
        try:
            query = self.query.value.strip()

            # Try as rank range: "2-8"
            if "-" in query:
                try:
                    start_str, end_str = query.split("-", 1)
                    start_rank = int(start_str.strip())
                    end_rank = int(end_str.strip())

                    if start_rank < 1 or end_rank > len(self.view.sorted_teams):
                        await interaction.response.send_message(
                            f"Invalid range. Must be between 1 and {len(self.view.sorted_teams)}.",
                            ephemeral=True,
                        )
                        return

                    self.view.rank_filter_active = True
                    self.view.rank_range = (start_rank, end_rank)
                    self.view.rank_number = None
                    self.view.search_keyword = None
                    self.view.page = 0

                    self.view.update_buttons()
                    embed = self.view.get_embed()
                    embed.title = f"Team List Ranks {start_rank}-{end_rank}"

                    await interaction.response.defer()
                    await interaction.followup.send(embed=embed, view=self.view, ephemeral=False)
                except ValueError:
                    await interaction.response.send_message(
                        "Invalid format. Use '5' for a single rank or '2-8' for a range.",
                        ephemeral=True,
                    )
                return

            # Try as single rank number
            if query.isdigit():
                rank = int(query)
                if rank < 1 or rank > len(self.view.sorted_teams):
                    await interaction.response.send_message(
                        f"Invalid rank. Must be between 1 and {len(self.view.sorted_teams)}.",
                        ephemeral=True,
                    )
                    return

                self.view.rank_filter_active = True
                self.view.rank_number = rank
                self.view.rank_range = None
                self.view.search_keyword = None
                self.view.page = 0

                self.view.update_buttons()
                embed = self.view.get_embed()
                embed.title = f"Team at Rank {rank}"

                await interaction.response.defer()
                await interaction.followup.send(embed=embed, view=self.view, ephemeral=False)
                return

            # Keyword search (name/callsign)
            self.view.search_keyword = query.lower()
            self.view.rank_filter_active = False
            self.view.rank_number = None
            self.view.rank_range = None
            self.view.page = 0

            self.view.update_buttons()
            embed = self.view.get_embed()
            if not self.view.filtered_teams:
                embed.description = f"No teams found matching '{query}'."

            await interaction.response.defer()
            await interaction.followup.send(embed=embed, view=self.view, ephemeral=False)

        except Exception as e:
            bot_logger.error(f"SearchTeamModal error: {e}", exc_info=True)

            if interaction.response.is_done():
                await interaction.followup.send(
                    f"❌ Search failed: {e}", ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    f"❌ Search failed: {e}", ephemeral=True
                )


class TeamListView(discord.ui.View):
    def __init__(self, author_id: int, teams_list: list, teams_per_page: int = 10):
        super().__init__(timeout=300)  # 5 minutes
        self.author_id = author_id
        self.page = 0
        self.teams_per_page = teams_per_page

        # state
        self.sort_ascending = False
        self.search_keyword = None
        self.rank_filter_active = False
        self.rank_number = None
        self.rank_range = None

        # base sorted list and rank lookup
        self.sorted_teams = sorted(
            teams_list,
            key=lambda x: float(x.get("points", 0) or 0),
            reverse=True,
        )
        self.rank_lookup = {
            t.get("callsign", ""): i + 1
            for i, t in enumerate(self.sorted_teams)
        }

        self.filtered_teams = []
        self.reload_data()
        self.update_buttons()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "❌ You cannot interact with this view.", ephemeral=True
            )
            return False
        return True

    def reload_data(self) -> None:
        """Apply current filters (rank/search) and sort."""
        if self.rank_filter_active:
            if self.rank_range:
                start_rank, end_rank = self.rank_range
                self.filtered_teams = self.sorted_teams[start_rank - 1 : end_rank]
            elif self.rank_number:
                if self.rank_number <= len(self.sorted_teams):
                    self.filtered_teams = [self.sorted_teams[self.rank_number - 1]]
                else:
                    self.filtered_teams = []
            else:
                self.filtered_teams = list(self.sorted_teams)
        elif self.search_keyword:
            kw = self.search_keyword
            self.filtered_teams = [
                t
                for t in self.sorted_teams
                if kw in t.get("callsign", "").lower()
                or kw in t.get("name", "").lower()
            ]
        else:
            # full list with current sort order
            self.filtered_teams = sorted(
                self.sorted_teams,
                key=lambda x: float(x.get("points", 0) or 0),
                reverse=not self.sort_ascending,
            )

    def get_sort_label(self) -> str:
        """Generate intuitive sort button label showing field and direction."""
        if self.sort_ascending:
            return "📊 ELO ↑"
        else:
            return "📊 ELO ↓"

    def get_embed(self) -> discord.Embed:
        self.reload_data()

        start = self.page * self.teams_per_page
        end = start + self.teams_per_page
        page_teams = self.filtered_teams[start:end]

        # title
        if self.rank_filter_active:
            if self.rank_range:
                title = f"Team List Ranks {self.rank_range[0]}-{self.rank_range[1]}"
            else:
                title = f"Team at Rank {self.rank_number}"
        elif self.search_keyword:
            title = f"Search Results for '{self.search_keyword}'"
        else:
            title = "📋 Team List"

        # color based on best rank on this page
        color = discord.Color.blue()
        if page_teams:
            top_rank = self.rank_lookup.get(page_teams[0].get("callsign", ""), 9999)
            if top_rank <= 10:
                color = discord.Color.gold()
            elif top_rank <= 20:
                color = discord.Color.light_gray()
            elif top_rank <= 35:
                color = discord.Color.from_rgb(205, 127, 50)
            else:
                color = discord.Color.green()

        embed = discord.Embed(title=title, color=color)

        if not page_teams:
            embed.description = "No teams to display."
        else:
            for team in page_teams:
                rank = self.rank_lookup.get(team.get("callsign", ""), "?")

                if isinstance(rank, int):
                    if rank == 1:
                        rank_emoji = "🥇"
                    elif rank == 2:
                        rank_emoji = "🥈"
                    elif rank == 3:
                        rank_emoji = "🥉"
                    else:
                        rank_emoji = f"#{rank}"
                else:
                    rank_emoji = "?"

                points = format_points(team.get("points", 0))
                name = team.get("name", "N/A")
                callsign = team.get("callsign", "N/A")
                region = team.get("region", "N/A")
                leader = team.get("leader", "N/A")

                embed.add_field(
                    name=f"{rank_emoji} {callsign} - {name}",
                    value=(
                        f"**Region:** {region}\n"
                        f"**Points:** {points}\n"
                        f"**Leader:** {leader}"
                    ),
                    inline=False,
                )

        total_pages = max(
            1, (len(self.filtered_teams) - 1) // self.teams_per_page + 1
        )
        sort_indicator = "↓ (Descending)" if not self.sort_ascending else "↑ (Ascending)"

        if self.rank_filter_active:
            if self.rank_range:
                footer = (
                    f"Showing ranks {self.rank_range[0]}-{self.rank_range[1]} "
                    f"({len(self.filtered_teams)} teams)"
                )
            else:
                footer = f"Rank {self.rank_number}"
        else:
            footer = (
                f"Page {self.page + 1}/{total_pages} | "
                f"Sort: ELO {sort_indicator} | Total: {len(self.filtered_teams)} teams"
            )

        embed.set_footer(text=footer)
        return embed

    def update_buttons(self) -> None:
        total_pages = max(
            1, (len(self.filtered_teams) - 1) // self.teams_per_page + 1
        )

        for child in self.children:
            if isinstance(child, discord.ui.Button):
                if child.label and "◀️" in child.label:
                    child.disabled = self.page == 0
                elif child.label and "▶️" in child.label:
                    child.disabled = self.page >= total_pages - 1
                elif child.label and "🗑️" in child.label:
                    child.disabled = (
                        not self.search_keyword and not self.rank_filter_active
                    )
                elif child.label and "📊" in child.label:
                    child.label = self.get_sort_label()

    @discord.ui.button(label="◀️ Prev", style=discord.ButtonStyle.secondary)
    async def prev_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if self.page > 0:
            self.page -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="🔍 Search", style=discord.ButtonStyle.primary)
    async def search_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.send_modal(SearchTeamModal(self))

    @discord.ui.button(label="📊 ELO ↓", style=discord.ButtonStyle.primary)
    async def sort_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.sort_ascending = not self.sort_ascending
        self.page = 0
        self.reload_data()
        self.update_buttons()
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="🗑️ Clear", style=discord.ButtonStyle.danger)
    async def clear_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.search_keyword = None
        self.rank_filter_active = False
        self.rank_number = None
        self.rank_range = None
        self.sort_ascending = False
        self.page = 0
        self.reload_data()
        self.update_buttons()
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="▶️ Next", style=discord.ButtonStyle.secondary)
    async def next_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        total_pages = max(
            1, (len(self.filtered_teams) - 1) // self.teams_per_page + 1
        )
        if self.page < total_pages - 1:
            self.page += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

# ============ SLASH COMMAND LOGIC ============

async def bulkaddteams(interaction: Interaction):
    """Bulk import teams from formatted text"""
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Admin only", ephemeral=True)
        return

    await interaction.response.send_modal(BulkTeamImportModal())


async def add_team(interaction: Interaction):
    if not hasattr(interaction.client, "partial_team_data"):
        interaction.client.partial_team_data = {}
    await interaction.response.send_modal(TeamModalStep1(interaction.user.id))


async def edit_team(interaction: Interaction, callsign: str):
    """Edit a team using DataManager"""
    try:
        # ✅ Load from DataManager
        team = await interaction.client.data_manager.find_team(callsign=callsign)

        if not team:
            await interaction.response.send_message(
                f"❌ Team **{callsign}** not found.",
                ephemeral=True
            )
            return

        if not can_manage_team(interaction, team):
            await interaction.response.send_message(
                "❌ You don't have permission to edit this team.",
                ephemeral=True
            )
            return

        await interaction.response.send_modal(EditTeamModalStep1(interaction.user.id, team))

    except Exception as e:
        bot_logger.error(f"Error in editteam: {e}", exc_info=True)
        await interaction.response.send_message(
            f"❌ An error occurred: {str(e)}",
            ephemeral=True
        )

async def delete_team(interaction: Interaction, team: str):
    """Delete a team using DataManager"""
    try:
        # ✅ Load teams from DataManager
        teams_list = await interaction.client.data_manager.get_teams()

        # Find team by callsign or name
        team_obj = next(
            (t for t in teams_list
             if t.get('callsign', '').lower().strip() == team.lower().strip()
             or t.get('name', '').lower().strip() == team.lower().strip()),
            None
        )

        if not team_obj:
            await interaction.response.send_message(
                f"❌ Team **{team}** not found.",
                ephemeral=True
            )
            return

        # Check permissions
        if not can_manage_team(interaction, team_obj):
            await interaction.response.send_message(
                f"❌ You don't have permission to delete team **{team_obj.get('callsign')}**.",
                ephemeral=True
            )
            return

        # ✅ Delete using DataManager (automatically saves to JSON)
        success = await interaction.client.data_manager.delete_team(team_obj.get('callsign'))

        if success:
            await interaction.response.send_message(
                f"✅ Team **{team_obj.get('name')}** ({team_obj.get('callsign')}) deleted.",
                ephemeral=True
            )
            bot_logger.info(f"Team {team_obj.get('callsign')} deleted by {interaction.user}")
        else:
            await interaction.response.send_message(
                f"❌ Failed to delete team. It may not exist.",
                ephemeral=True
            )

    except Exception as e:
        bot_logger.error(f"Error in delete_team: {e}", exc_info=True)
        try:
            await interaction.response.send_message(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )
        except:
            await interaction.followup.send(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )

async def set_team_extra(interaction: Interaction, callsign: str, contacts: str | None = None):
    team = await interaction.client.data_manager.find_team(callsign=callsign)
    if not team:
        await interaction.response.send_message("❌ Team not found.", ephemeral=True)
        return

    if not can_manage_team(interaction, team):
        await interaction.response.send_message(
            "❌ You don't have permission to edit this team.", ephemeral=True
        )
        return

    if contacts:
        mentioned_ids = [m.strip("<@!>") for m in contacts.split() if m.startswith("<@")]
        # ✅ Update using data_manager
        await interaction.client.data_manager.update_team(
            callsign,
            {"contacts": ",".join(mentioned_ids)}
        )

    await interaction.response.send_modal(TeamActiveTimesModal(interaction.user.id, team))

async def set_owner(interaction: Interaction, callsign: str, user: discord.User):
    if not (
        interaction.user.guild_permissions.administrator
        or discord.utils.get(interaction.user.roles, name="Bot Manager")
    ):
        await interaction.response.send_message(
            "❌ You don't have permission to use this command.",
            ephemeral=True,
        )
        return

    team = await interaction.client.data_manager.find_team(callsign=callsign)
    if not team:
        await interaction.response.send_message("❌ Team not found.", ephemeral=True)
        return

    old_owner = team.get("owner_id", "system")  # ✅ FIXED: snake_case

    # ✅ Use snake_case for owner_id
    updated_data = {'owner_id': str(user.id)}  # ✅ FIXED: was ownerid

    # ✅ DataManager automatically saves to JSON
    success = await interaction.client.data_manager.update_team(
        callsign,
        updated_data
    )

    if success:
        await interaction.response.send_message(
            f"✅ Owner for team **{team['name']}** ({team['callsign']}) changed from {old_owner} to {user.mention}.",
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            "❌ Failed to update team owner.",
            ephemeral=True
        )

async def team_owner(interaction: Interaction, callsign: str):
    team = await interaction.client.data_manager.find_team(callsign=callsign)
    if not team:
        await interaction.response.send_message("❌ Team not found.", ephemeral=True)
        return

    owner_id = team.get("owner_id", "system")
    if owner_id == "system":
        owner_text = "**System** (no owner assigned)"
    else:
        try:
            owner_user = await interaction.client.fetch_user(int(owner_id))
            owner_text = f"{owner_user.mention} (`{owner_id}`)"
        except Exception:
            owner_text = f"Unknown User (`{owner_id}`)"

    embed = discord.Embed(
        title=f"Team Owner: {team['name']}",
        description=f"**Callsign:** {team['callsign']}\n**Owner:** {owner_text}",
        color=discord.Color.blue(),
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def list_teams(interaction: Interaction):
    # ✅ Get from data_manager
    teams_list = await interaction.client.data_manager.get_teams()

    if not teams_list:  # ✅ FIXED: check teams_list, not global teams
        await interaction.response.send_message("❌ No teams found.", ephemeral=True)
        return

    view = TeamListView(interaction.user.id, teams_list, teams_per_page=10)
    await interaction.response.send_message(
        embed=view.get_embed(), view=view, ephemeral=True
    )

async def teamid(interaction: Interaction, team: str):
    await interaction.response.defer(ephemeral=False)

    # ✅ Get teams from data_manager
    teams_list = await interaction.client.data_manager.get_teams()

    # Find the team object
    team_obj = next(
        (t for t in teams_list if t["callsign"].lower().strip() == team.lower().strip()
         or t["name"].lower().strip() == team.lower().strip()),
        None
    )

    if not team_obj:
        await interaction.followup.send(f"❌ Team '{team}' not found.")
        return

    # Sort teams by points descending to calculate rank
    sorted_teams = sorted(teams_list, key=lambda x: float(x.get("points", 0)), reverse=True)
    rank = next((i + 1 for i, t in enumerate(sorted_teams) if t == team_obj), None)

    # Select template based on rank
    if rank <= 10:
        template_file = "GoldID_Template.png"
    elif rank <= 20:
        template_file = "SilverID_Template.png"
    elif rank <= 35:
        template_file = "BronzeID_Template.png"
    else:
        template_file = "GeneralID_Template.png"

    # FIX: Build full path to template file
    template_path = os.path.join(TEMPLATE_PATH, template_file)

    try:
        base_image = Image.open(template_path).convert("RGBA")
    except FileNotFoundError:
        await interaction.followup.send(f"❌ Template image '{template_file}' not found at `{template_path}`")
        return

    draw = ImageDraw.Draw(base_image)

    # Fonts
    try:
        font_big = ImageFont.truetype(os.path.join(FONT_DIR, "ggsans-Bold.ttf"), size=100)
        font_medium = ImageFont.truetype(os.path.join(FONT_DIR, "ggsans-Bold.ttf"), size=80)
        font_small = ImageFont.truetype(os.path.join(FONT_DIR, "ggsans-Medium.ttf"), size=50)
    except IOError:
        font_big = font_medium = font_small = ImageFont.load_default()

    # --- TEXT POSITIONS ---
    draw.text((985, 640), f"Team Name: {team_obj['name']}", fill="white", font=font_medium)
    draw.text((985, 830), f"Callsign: {team_obj['callsign']}", fill="white", font=font_medium)
    draw.text((2020, 830), f"Region: {team_obj['region']}", fill="white", font=font_medium)
    draw.text((985, 1025), f"Leader: {team_obj.get('leader', 'N/A')}", fill="white", font=font_medium)
    draw.text((985, 1220), f"Team Rep: {team_obj.get('team_rep', 'N/A')}", fill="white", font=font_medium)
    draw.text((985, 1420), f"Ban Rep: {team_obj.get('ban_rep', 'N/A')}", fill="white", font=font_medium)

    # Determine rank color for the outline
    if rank <= 10:
        stroke_color = "gold"
    elif rank <= 20:
        stroke_color = "silver"
    elif rank <= 35:
        stroke_color = "sienna"  # bronze-like
    else:
        stroke_color = "lightgreen"

    rank_text = f"Rank: #{rank}"
    draw.text(
        (505, 1500),
        rank_text,
        font=font_medium,
        fill="black",  # main text color
        stroke_width=4,  # thickness of outline
        stroke_fill=stroke_color,  # outline color
        anchor="mm"
    )

    # --- ELO Points ---
    elo_points = float(team_obj.get("points", 0) or 0)
    elo_value = f"{elo_points:.2f}".rstrip("0").rstrip(".")
    draw.text((505, 1600), f"ELO Points: {elo_value}", fill="black", font=font_medium, anchor="mm")

    # --- Team Logo ---
    if team_obj.get("logo_url"):
        try:
            # Fetch fresh image each time
            response = requests.get(team_obj["logo_url"], timeout=10)
            response.raise_for_status()  # Ensure the URL worked
            logo = Image.open(io.BytesIO(response.content)).convert("RGBA")

            # Resize and paste as before
            max_size = (835, 835)
            logo.thumbnail(max_size, Image.Resampling.LANCZOS)

            logo_bg = Image.new("RGBA", max_size, (0, 0, 0, 0))
            x = (max_size[0] - logo.width) // 2
            y = (max_size[1] - logo.height) // 2
            logo_bg.paste(logo, (x, y), logo)
            base_image.paste(logo_bg, (77, 445), logo_bg)

        except Exception as e:
            bot_logger.error(f"Logo load error: {e}")

    # --- Footer with date/time ---
    now = datetime.now()
    footer_text = now.strftime("Created on: %Y-%m-%d %H:%M:%S")
    bbox = draw.textbbox((0, 0), footer_text, font=font_small)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    width, height = base_image.size
    footer_position = ((width - text_width) // 2, height - text_height - 20)
    draw.text(footer_position, footer_text, fill="black", font=font_small)

    # --- Save and send ---
    output_buffer = io.BytesIO()
    base_image.save(output_buffer, format="PNG")
    output_buffer.seek(0)
    file = discord.File(fp=output_buffer, filename=f"{team_obj['callsign']}_id.png")
    await interaction.followup.send(
        f"✅ Team ID for **{team_obj['name']}** (Rank #{rank})",
        file=file
    )


# --- Logo Command with Dropdown Menu ---
async def logo(interaction: Interaction, team: str):
    """Manage a team's logo with View/Update/Delete options"""
    team_obj = next(
        (
            t
            for t in teams
            if t.get("callsign", "").lower().strip() == team.lower().strip()
               or t.get("name", "").lower().strip() == team.lower().strip()
        ),
        None,
    )

    if not team_obj:
        await interaction.response.send_message(
            f"❌ Team '{team}' not found.", ephemeral=True
        )
        return

    # Show dropdown menu with options
    await interaction.response.send_message(
        f"⚙️ What do you want to do with **{team_obj.get('callsign', 'Unknown')}**'s logo?",
        view=LogoActionView(team_obj, interaction.user),
        ephemeral=True
    )


# --- Dropdown View for Logo Actions ---
class LogoActionView(discord.ui.View):
    def __init__(self, team_obj, user):
        super().__init__(timeout=60)
        self.team_obj = team_obj
        self.user = user

        self.select = discord.ui.Select(
            placeholder="Choose an action...",
            options=[
                discord.SelectOption(
                    label="View",
                    value="view",
                    description="View current logo",
                    emoji="👁️"
                ),
                discord.SelectOption(
                    label="Update",
                    value="update",
                    description="Update the logo URL",
                    emoji="✏️"
                ),
                discord.SelectOption(
                    label="Delete",
                    value="delete",
                    description="Remove the logo",
                    emoji="🗑️"
                ),
            ]
        )
        self.select.callback = self.action_chosen
        self.add_item(self.select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Only allow the original user to interact"""
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "❌ This menu is not for you.", ephemeral=True
            )
            return False
        return True

    async def action_chosen(self, interaction: Interaction):
        choice = self.select.values[0]

        # Check permissions for Update and Delete actions
        if choice in ["update", "delete"]:
            if not can_manage_team(interaction, self.team_obj):
                await interaction.response.send_message(
                    "⛔ You don't have permission to perform this action.",
                    ephemeral=True
                )
                return

        if choice == "view":
            logo_url = self.team_obj.get("logo_url")
            if not logo_url:
                await interaction.response.send_message(
                    "ℹ️ This team has no logo set.",
                    ephemeral=True
                )
            else:
                embed = discord.Embed(
                    title=f"Logo for {self.team_obj.get('callsign', 'Unknown')}",
                    color=discord.Color.blue()
                )
                embed.set_image(url=logo_url)
                embed.add_field(
                    name="Team Name",
                    value=self.team_obj.get("name", "Unknown")
                )
                embed.add_field(
                    name="Logo URL",
                    value=f"[Click here]({logo_url})",
                    inline=False
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)

        elif choice == "delete":
            # Confirm deletion
            confirm_view = ConfirmDeleteLogoView(self.team_obj)
            await interaction.response.send_message(
                f"⚠️ Are you sure you want to remove the logo for **{self.team_obj.get('callsign')}**?",
                view=confirm_view,
                ephemeral=True
            )

        elif choice == "update":
            # Open modal to update logo
            await interaction.response.send_modal(UpdateLogoModal(self.team_obj))


# --- Confirmation View for Delete ---
class ConfirmDeleteLogoView(discord.ui.View):
    def __init__(self, team_obj):
        super().__init__(timeout=30)
        self.team_obj = team_obj

    @discord.ui.button(label="Yes, Delete", style=discord.ButtonStyle.danger)
    async def confirm_delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        # ✅ Use DataManager with underscores
        updated_data = {'logourl': None}
        success = await interaction.client.data_manager.update_team(
            self.teamobj.get('callsign'),
            updated_data
        )

        if success:
            await interaction.response.send_message(
                f"✅ Logo removed for team **{self.teamobj.get('callsign')}**.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "❌ Failed to remove logo.",
                ephemeral=True
            )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "❌ Logo deletion cancelled.",
            ephemeral=True
        )
        self.stop()


# --- Modal for Updating Logo (Enhanced) ---
class UpdateLogoModal(discord.ui.Modal, title="Update Team Logo"):
    def __init__(self, team_obj):
        super().__init__()
        self.team_obj = team_obj

        self.logo_url = discord.ui.TextInput(
            label="New Logo URL",
            placeholder="Paste image URL here (e.g., https://i.imgur.com/...)",
            style=discord.TextStyle.short,
            default=team_obj.get("logo_url", ""),
            required=True
        )
        self.add_item(self.logo_url)

    async def on_submit(self, interaction: Interaction):
        new_url = self.logo_url.value.strip()

        # Basic URL validation
        if not new_url.startswith(("http://", "https://")):
            await interaction.response.send_message(
                "❌ Invalid URL. Must start with http:// or https://",
                ephemeral=True
            )
            return

        self.team_obj["logo_url"] = new_url
        save_teams_csv()
        save_json(TEAMS_JSON_FILE, teams)

        # Show preview
        embed = discord.Embed(
            title="✅ Logo Updated Successfully",
            description=f"Logo for **{self.team_obj.get('callsign')}** has been updated.",
            color=discord.Color.green()
        )
        embed.set_thumbnail(url=new_url)
        embed.add_field(name="Team", value=self.team_obj.get("name", "Unknown"))

        await interaction.response.send_message(embed=embed, ephemeral=True)

async def team_info(interaction: Interaction, team: str):
    team_obj = next(
        (
            t
            for t in teams
            if t["callsign"].lower().strip() == team.lower().strip()
            or t["name"].lower().strip() == team.lower().strip()
        ),
        None,
    )
    if not team_obj:
        await interaction.response.send_message(
            f"❌ Team '{team}' not found.", ephemeral=True
        )
        return

    sorted_teams_desc = sorted(
        teams, key=lambda x: float(x.get("points", 0)) or 0, reverse=True
    )
    rank_lookup = {t["callsign"]: i + 1 for i, t in enumerate(sorted_teams_desc)}
    rank = rank_lookup.get(team_obj.get("callsign"), "?")

    if isinstance(rank, int):
        if rank <= 10:
            rank_emoji = "🥇"
        elif rank <= 20:
            rank_emoji = "🥈"
        elif rank <= 35:
            rank_emoji = "🥉"
        else:
            rank_emoji = "📊"
    else:
        rank_emoji = "📊"

    points = format_points(team_obj.get("points", 0))
    embed = discord.Embed(
        title=f"Team Info: {team_obj.get('callsign', 'Unknown')}",
        description=f"**Rank:** {rank_emoji} Rank {rank}",
        color=discord.Color.blue(),
    )
    embed.add_field(name="Full Name", value=team_obj.get("name", "Unknown"), inline=False)
    embed.add_field(name="Region", value=team_obj.get("region", "Unknown"), inline=False)
    embed.add_field(name="ELO Points", value=points, inline=False)
    embed.add_field(name="Leader", value=team_obj.get("leader", "N/A"), inline=False)
    embed.add_field(name="Team Rep", value=team_obj.get("team_rep", "N/A"), inline=False)
    embed.add_field(name="Ban Rep", value=team_obj.get("ban_rep", "N/A"), inline=False)

    owner_id = team_obj.get("owner_id", "system")
    if owner_id == "system":
        owner_text = "System"
    else:
        try:
            owner_user = await interaction.client.fetch_user(int(owner_id))
            owner_text = f"{owner_user.mention}"
        except Exception:
            owner_text = f"Unknown (`{owner_id}`)"
    embed.add_field(name="Owner", value=owner_text, inline=False)

    if team_obj.get("contacts"):
        mentions = ", ".join(
            f"<@{uid.strip()}>" for uid in team_obj["contacts"].split(",") if uid.strip()
        )
        embed.add_field(name="Contacts", value=mentions or "None", inline=False)

    if team_obj.get("active_times"):
        try:
            start_ts, end_ts = team_obj["active_times"].split("-")
            embed.add_field(
                name="Active Times",
                value=f"{start_ts}ts - {end_ts}ts",
                inline=False,
            )
        except Exception:
            embed.add_field(
                name="Active Times",
                value=team_obj["active_times"],
                inline=False,
            )

    if team_obj.get("logo_url"):
        embed.set_thumbnail(url=team_obj["logo_url"])

    await interaction.response.send_message(embed=embed, ephemeral=True)

def init_teams_module(bot_ref, teams_ref):
    """
    Called from main.py after bot is created.
    Wires globals and registers all slash commands.
    """
    global bot, teams
    bot = bot_ref
    teams = teams_ref

    # Register commands

    @bot.tree.command(name="bulkaddteams",description="Bulk import multiple teams at once",guilds=GUILD_OBJS)
    async def bulkaddteams_cmd(interaction: Interaction):
        await bulkaddteams(interaction)

    @bot.tree.command(name="addteam", description="Add a new team", guilds=GUILD_OBJS)
    async def _addteam(interaction: Interaction):
        await add_team(interaction)

    @bot.tree.command(name="editteam", description="Edit an existing team", guilds=GUILD_OBJS)
    @app_commands.describe(callsign="The team callsign to edit")
    async def _editteam(interaction: Interaction, callsign: str):
        await edit_team(interaction, callsign)

    @bot.tree.command(name="deleteteam", description="Delete a team", guilds=GUILD_OBJS)
    @app_commands.describe(team="Team callsign or name to delete")
    async def _deleteteam(interaction: Interaction, team: str):
        await delete_team(interaction, team)

    @bot.tree.command(name="setteamextra", description="Set or edit pingable contacts and active times for a team", guilds=GUILD_OBJS)
    @app_commands.describe(
        callsign="Team callsign",
        contacts="Mention users separated by spaces"
    )
    async def _setteamextra(interaction: Interaction, callsign: str, contacts: str = None):
        await set_team_extra(interaction, callsign, contacts)

    @bot.tree.command(name="setowner", description="Change the owner of a team", guilds=GUILD_OBJS)
    @app_commands.describe(
        callsign="The team callsign to update",
        user="The new owner (mention)"
    )
    async def _setowner(interaction: Interaction, callsign: str, user: discord.User):
        await set_owner(interaction, callsign, user)

    @bot.tree.command(name="teamowner", description="Check the data owner of a team", guilds=GUILD_OBJS)
    @app_commands.describe(callsign="The team callsign to check")
    async def _teamowner(interaction: Interaction, callsign: str):
        await team_owner(interaction, callsign)

    @bot.tree.command(name="teamlist", description="List all teams", guilds=GUILD_OBJS)
    async def _teamlist(interaction: Interaction):
        await list_teams(interaction)

    @bot.tree.command(name="teamid", description="Generate a team ID image", guilds=GUILD_OBJS)
    @app_commands.describe(team="Team Callsign or Full Name")
    async def _teamid(interaction: Interaction, team: str):
        await teamid(interaction, team)

    @bot.tree.command(name="logo", description="Manage a team's logo", guilds=GUILD_OBJS)
    @app_commands.describe(team="Team callsign or name")
    async def _logo(interaction: Interaction, team: str):
        await logo(interaction, team)

    @bot.tree.command(name="teaminfo", description="Get full details of a team", guilds=GUILD_OBJS)
    @app_commands.describe(team="Enter the team callsign or full name")
    async def _teaminfo(interaction: Interaction, team: str):
        await team_info(interaction, team)

    @bot.tree.command(
        name="importteamscsv",
        description="Import teams from a CSV file",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(file="CSV file with team data")
    async def importteamscsv(interaction: Interaction, file: discord.Attachment):
        """Import teams from CSV attachment with flexible headers and partial updates."""
        print("=" * 50)
        print("CSV IMPORT COMMAND TRIGGERED!")
        print(f"User: {interaction.user} ID: {interaction.user.id}")
        print(f"File: {file.filename} ({file.size} bytes)")
        print("=" * 50)

        try:
            # 1) Admin check
            print("Step 1: Checking admin permissions...")
            if not check_admin(interaction):
                print("User is NOT admin - denying access")
                await interaction.response.send_message("❌ Admin only.", ephemeral=True)
                return
            print("✅ Admin check passed!")

            # 2) Defer interaction
            print("Step 2: Deferring interaction...")
            await interaction.response.defer(ephemeral=False)
            print("✅ Defer successful!")

            # 3) Read file data
            print("Step 3: Reading file data...")
            csv_data = await file.read()
            print(f"✅ File read: {len(csv_data)} bytes")

            # 4) Decode using multiple encodings
            print("Step 4: Decoding (trying multiple encodings)...")
            encodings_to_try = ["utf-8", "utf-8-sig", "latin-1", "cp1252", "iso-8859-1"]
            csv_content = None

            for encoding in encodings_to_try:
                try:
                    csv_content = csv_data.decode(encoding)
                    print(f"✅ Successfully decoded with encoding: {encoding}")
                    break
                except UnicodeDecodeError:
                    print(f"❌ Failed to decode with {encoding}, trying next...")
                    continue

            if csv_content is None:
                raise ValueError("Could not decode CSV with any supported encoding.")

            print(f"✅ Decoded {len(csv_content)} characters")
            print("First 200 chars:\n", csv_content[:200])

            # 5) Parse CSV with DictReader
            print("Step 5: Parsing CSV with DictReader...")
            import csv as csv_module
            reader = csv_module.DictReader(csv_content.splitlines())

            if not reader.fieldnames:
                raise ValueError("CSV has no header row. Please include a header line.")

            print("📋 Original CSV headers:", reader.fieldnames)

            # 6) Map headers to internal keys
            header_map = map_csv_headers(reader.fieldnames)
            print("🗺️ Mapped headers:", header_map)

            # Only name and callsign are required
            required_fields = {"name", "callsign"}
            found_fields = set(header_map.values())
            missing = required_fields - found_fields
            if missing:
                raise ValueError(
                    f"Missing required columns: {', '.join(missing)}. "
                    f"Found headers: {reader.fieldnames}"
                )

            # Check which optional fields are present
            has_region = "region" in found_fields
            has_points = "points" in found_fields
            has_leader = any("leader" in h.lower() for h in reader.fieldnames)
            has_team_rep = any(
                "team_rep" in h.lower() or "team rep" in h.lower() or "teamrep" in h.lower() for h in reader.fieldnames)
            has_ban_rep = any(
                "ban_rep" in h.lower() or "ban rep" in h.lower() or "banrep" in h.lower() for h in reader.fieldnames)
            has_logo_url = any(
                "logo_url" in h.lower() or "logo" in h.lower() or "logourl" in h.lower() for h in reader.fieldnames)

            print(f"📊 Optional fields detected:")
            print(f"   - region: {has_region}")
            print(f"   - points: {has_points}")
            print(f"   - leader: {has_leader}")
            print(f"   - team_rep: {has_team_rep}")
            print(f"   - ban_rep: {has_ban_rep}")
            print(f"   - logo_url: {has_logo_url}")

            # 7) Process rows
            print("Step 6: Processing rows...")
            successful = 0
            updated = 0
            failed = []

            for idx, row in enumerate(reader):
                print(f"\n📝 Row {idx + 1}: {row}")
                try:
                    # Extract required fields
                    callsign = get_mapped_value(row, header_map, "callsign")
                    name = get_mapped_value(row, header_map, "name")

                    if not callsign or not name:
                        error_msg = f"Row {idx + 1}: Missing required data (callsign or name)"
                        print(f"❌ {error_msg}")
                        failed.append(error_msg)
                        continue

                    # Normalize strings
                    callsign = callsign.strip()
                    name = name.strip()

                    print(f"   Callsign: {callsign}, Name: {name}")

                    # ✅ Check if team exists using data_manager (O(1) indexed lookup)
                    existing_team = await interaction.client.data_manager.find_team(callsign=callsign)

                    if existing_team:
                        # ============================================================
                        # UPDATE EXISTING TEAM (Partial Update)
                        # ============================================================
                        print(f"   🔄 UPDATING existing team: {callsign} - {name}")

                        updated_data = {}

                        # Always update name (even if same, ensures consistency)
                        if name != existing_team.get("name"):
                            updated_data["name"] = name
                            print(f"      - Name: {existing_team.get('name')} → {name}")

                        # Update region only if present in CSV
                        if has_region:
                            region = get_mapped_value(row, header_map, "region")
                            if region:
                                region = region.strip()
                                if region != existing_team.get("region"):
                                    updated_data["region"] = region
                                    print(f"      - Region: {existing_team.get('region')} → {region}")

                        # Update points only if present in CSV
                        if has_points:
                            points_raw = get_mapped_value(row, header_map, "points", 0)
                            try:
                                if isinstance(points_raw, str):
                                    points_val = float(points_raw.replace(",", "").strip() or 0)
                                else:
                                    points_val = float(points_raw or 0)

                                if points_val != existing_team.get("points"):
                                    updated_data["points"] = points_val
                                    print(f"      - Points: {existing_team.get('points')} → {points_val}")
                            except (ValueError, TypeError) as e:
                                print(f"      ⚠️ Invalid points value '{points_raw}', skipping")

                        # Update leader only if present in CSV
                        if has_leader:
                            leader_val = (row.get("leader") or row.get("Leader") or "").strip()
                            if leader_val and leader_val != existing_team.get("leader"):
                                updated_data["leader"] = leader_val
                                print(f"      - Leader: {existing_team.get('leader')} → {leader_val}")

                        # ✅ Update team_rep only if present in CSV (snake_case)
                        if has_team_rep:
                            team_rep_val = (
                                    row.get("team_rep") or row.get("TeamRep") or
                                    row.get("Team Rep") or row.get("teamrep") or ""
                            ).strip()
                            if team_rep_val and team_rep_val != existing_team.get("team_rep"):
                                updated_data["team_rep"] = team_rep_val
                                print(f"      - Team Rep: {existing_team.get('team_rep')} → {team_rep_val}")

                        # ✅ Update ban_rep only if present in CSV (snake_case)
                        if has_ban_rep:
                            ban_rep_val = (
                                    row.get("ban_rep") or row.get("BanRep") or
                                    row.get("Ban Rep") or row.get("banrep") or ""
                            ).strip()
                            if ban_rep_val and ban_rep_val != existing_team.get("ban_rep"):
                                updated_data["ban_rep"] = ban_rep_val
                                print(f"      - Ban Rep: {existing_team.get('ban_rep')} → {ban_rep_val}")

                        # ✅ Update logo_url only if present in CSV (snake_case)
                        if has_logo_url:
                            logo_url_val = (
                                    row.get("logo_url") or row.get("LogoURL") or
                                    row.get("Logo") or row.get("logourl") or ""
                            ).strip()
                            if logo_url_val and logo_url_val != existing_team.get("logo_url"):
                                updated_data["logo_url"] = logo_url_val
                                print(f"      - Logo URL: {existing_team.get('logo_url')} → {logo_url_val}")

                        # ✅ Apply updates using data_manager (atomic save)
                        if updated_data:
                            success = await interaction.client.data_manager.update_team(
                                callsign,
                                updated_data
                            )
                            if success:
                                updated += 1
                                print(f"   ✅ Updated: {callsign} - {name}")
                            else:
                                error_msg = f"Row {idx + 1}: Failed to update {callsign}"
                                print(f"   ❌ {error_msg}")
                                failed.append(error_msg)
                        else:
                            print(f"   ℹ️ No changes detected for {callsign}, skipping update")

                    else:
                        # ============================================================
                        # CREATE NEW TEAM
                        # ============================================================
                        print(f"   ➕ CREATING new team: {callsign} - {name}")

                        # ✅ Build team with snake_case naming
                        team = {
                            "callsign": callsign,
                            "name": name,
                            "owner_id": str(interaction.user.id),  # ✅ snake_case
                        }

                        # Add region if present, otherwise "Unknown"
                        if has_region:
                            region = get_mapped_value(row, header_map, "region")
                            team["region"] = region.strip() if region else "Unknown"
                            print(f"      - Region: {team['region']}")
                        else:
                            team["region"] = "Unknown"
                            print(f"      - Region: Unknown (not in CSV)")

                        # Add points if present
                        if has_points:
                            points_raw = get_mapped_value(row, header_map, "points", 0)
                            try:
                                if isinstance(points_raw, str):
                                    points_val = float(points_raw.replace(",", "").strip() or 0)
                                else:
                                    points_val = float(points_raw or 0)
                                team["points"] = points_val
                                print(f"      - Points: {points_val}")
                            except (ValueError, TypeError):
                                team["points"] = 0.0
                                print(f"      - Points: 0.0 (invalid value in CSV)")
                        else:
                            team["points"] = 0.0
                            print(f"      - Points: 0.0 (not in CSV)")

                        # Add optional fields only if present
                        if has_leader:
                            leader_val = (row.get("leader") or row.get("Leader") or "").strip()
                            team["leader"] = leader_val if leader_val else None
                            print(f"      - Leader: {team['leader']}")
                        else:
                            team["leader"] = None

                        # ✅ team_rep with snake_case
                        if has_team_rep:
                            team_rep_val = (
                                    row.get("team_rep") or row.get("TeamRep") or
                                    row.get("Team Rep") or row.get("teamrep") or ""
                            ).strip()
                            team["team_rep"] = team_rep_val if team_rep_val else None
                            print(f"      - Team Rep: {team['team_rep']}")
                        else:
                            team["team_rep"] = None

                        # ✅ ban_rep with snake_case
                        if has_ban_rep:
                            ban_rep_val = (
                                    row.get("ban_rep") or row.get("BanRep") or
                                    row.get("Ban Rep") or row.get("banrep") or ""
                            ).strip()
                            team["ban_rep"] = ban_rep_val if ban_rep_val else None
                            print(f"      - Ban Rep: {team['ban_rep']}")
                        else:
                            team["ban_rep"] = None

                        # ✅ logo_url with snake_case
                        if has_logo_url:
                            logo_url_val = (
                                    row.get("logo_url") or row.get("LogoURL") or
                                    row.get("Logo") or row.get("logourl") or ""
                            ).strip()
                            team["logo_url"] = logo_url_val if logo_url_val else None
                            print(f"      - Logo URL: {team['logo_url']}")
                        else:
                            team["logo_url"] = None

                        # ✅ Add team using data_manager (atomic save)
                        success = await interaction.client.data_manager.add_team(team)
                        if success:
                            successful += 1
                            print(f"   ✅ Added: {callsign} - {name}")
                        else:
                            error_msg = f"Row {idx + 1}: Failed to add {callsign} (duplicate?)"
                            print(f"   ❌ {error_msg}")
                            failed.append(error_msg)

                except Exception as e:
                    error_msg = f"Row {idx + 1}: error {str(e)[:50]}"
                    print(f"❌ {error_msg}")
                    failed.append(error_msg)

            # 8) Import summary
            print("\n" + "=" * 50)
            print("📊 IMPORT SUMMARY")
            print("=" * 50)
            print(f"✅ New teams created: {successful}")
            print(f"🔄 Teams updated: {updated}")
            print(f"❌ Failed rows: {len(failed)}")
            print("=" * 50)

            # 9) Build result embed
            print("Step 7: Building result embed...")

            # ✅ Get current team count from data_manager
            teams_list = await interaction.client.data_manager.get_teams()

            embed = discord.Embed(
                title="📊 CSV Import Results",
                color=discord.Color.green() if (successful > 0 or updated > 0) else discord.Color.red()
            )

            embed.add_field(name="✅ New Teams", value=f"{successful}", inline=True)
            embed.add_field(name="🔄 Updated", value=f"{updated}", inline=True)
            embed.add_field(name="❌ Failed", value=str(len(failed)), inline=True)

            # Show failed rows (max 5)
            if failed and len(failed) <= 5:
                embed.add_field(
                    name="Failed Rows",
                    value="\n".join(failed),
                    inline=False
                )
            elif failed:
                embed.add_field(
                    name="Failed Rows (showing first 5)",
                    value="\n".join(failed[:5]) + f"\n... and {len(failed) - 5} more",
                    inline=False
                )

            # Add helpful info if there were failures
            if failed:
                embed.add_field(
                    name="💡 Common Issues",
                    value=(
                        "• Missing callsign or name columns\n"
                        "• Invalid points format (use numbers only)\n"
                        "• Duplicate team callsigns/names\n"
                        "• Check your CSV headers match the format"
                    ),
                    inline=False
                )

            embed.set_footer(text=f"Total teams now: {len(teams_list)}")
            embed.timestamp = discord.utils.utcnow()

            # 10) Send result
            print("Step 8: Sending followup message...")
            await interaction.followup.send(embed=embed)
            print("✅ IMPORT COMPLETE!")
            print("=" * 50 + "\n")

            bot_logger.info(
                f"CSV import by {interaction.user}: "
                f"{successful} new, {updated} updated, {len(failed)} failed"
            )

        except ValueError as e:
            # User-friendly errors (missing columns, etc.)
            print("=" * 50)
            print("⚠️ VALIDATION ERROR:", e)
            print("=" * 50)
            bot_logger.warning(f"CSV import validation error: {e}")

            try:
                await interaction.followup.send(
                    f"❌ **Import Failed**\n\n{str(e)}\n\n"
                    f"💡 **Required columns:** `callsign` (or tag), `name` (or team name)\n"
                    f"**Optional columns:** region, points, leader, team_rep, ban_rep, logo_url",
                    ephemeral=True
                )
            except Exception:
                try:
                    await interaction.response.send_message(
                        f"❌ Import failed: {str(e)}",
                        ephemeral=True
                    )
                except Exception:
                    pass

        except Exception as e:
            # Unexpected errors
            print("=" * 50)
            print("💥 FATAL ERROR:", e)
            print("=" * 50)
            import traceback
            traceback.print_exc()
            bot_logger.error(f"CSV import error: {e}", exc_info=True)

            error_message = (
                f"❌ **Import Failed**\n\n"
                f"An unexpected error occurred: {str(e)}\n\n"
                f"Please check:\n"
                f"• File is a valid CSV\n"
                f"• Headers are present\n"
                f"• Data is properly formatted\n\n"
                f"If the issue persists, contact an administrator."
            )

            try:
                await interaction.followup.send(error_message, ephemeral=True)
            except Exception:
                try:
                    await interaction.response.send_message(error_message, ephemeral=True)
                except Exception:
                    pass

    print("✅ Teams commands registered")

