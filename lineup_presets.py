import discord
from discord import ui, Interaction, TextStyle
from discord.ui import Modal, TextInput, View, Button, Select
from discord import app_commands
import json
from datetime import datetime
from typing import Optional, Dict, List
from config import PRESETSFILE, SHIPTIERSFILE, TOURNAMENTS_FILE, GUILD_OBJS, BOT_MANAGER_ROLE
from utils import load_json, save_json, bot_logger
import logging
import unicodedata
import re

def normalize_ship_name(name: str) -> str:
    """Normalize: lowercase + remove accents"""
    name = name.lower().strip()
    name = unicodedata.normalize('NFKD', name)
    name = ''.join([c for c in name if not unicodedata.combining(c)])
    return ' '.join(name.split())

def extract_ship_aliases(ship_name: str) -> list:
    """Extract aliases from parentheses.
    'Z-52 (Sharki)' → ['z-52 (sharki)', 'z-52', 'sharki']"""
    normalized = normalize_ship_name(ship_name)
    aliases = [normalized]

    match = re.match(r'^(.+?)\s*\((.+?)\)$', normalized)
    if match:
        aliases.append(match.group(1).strip())  # "z-52"
        aliases.append(match.group(2).strip())  # "sharki"

    return aliases

def find_ship_match(user_input: str, tier_ships: dict) -> str:
    """Find ship considering all aliases"""
    normalized_input = normalize_ship_name(user_input)

    for tier_ship in tier_ships.keys():
        ship_aliases = extract_ship_aliases(tier_ship)
        if normalized_input in ship_aliases:
            return tier_ship

    return None

bot = None

_cached_presets = []
_cached_ship_tiers = []
_cached_tournaments = []

def get_presets():
    """✅ ALWAYS load fresh from JSON - NO CACHING"""
    data = load_json(PRESETSFILE, {"presets": []})
    return data.get("presets", [])

def get_ship_tiers():
    """✅ ALWAYS load fresh from JSON - NO CACHING"""
    data = load_json(SHIPTIERSFILE, {"tiers": []})
    return data.get("tiers", [])


def save_presets(presets_list):
    """Save presets directly - NO GLOBALS"""
    # Use the data manager instead of direct file writes
    import asyncio
    from data_manager import data_manager

    # Convert list to dict format expected by data_manager
    presets_dict = {"presets": presets_list}

    # Save through data_manager (this updates its internal cache)
    asyncio.create_task(data_manager.save_presets(presets_dict))

    bot_logger.info(f"Saved {len(presets_list)} presets to DataManager")


def save_ship_tiers(tiers_list):
    """Save ship tiers directly - NO GLOBALS"""
    import asyncio
    from data_manager import data_manager

    # Convert list to dict format
    tiers_dict = {"tiers": tiers_list}

    # Save through data_manager
    asyncio.create_task(data_manager.save_ship_tiers(tiers_dict))

    bot_logger.info(f"Saved {len(tiers_list)} tiers to DataManager")

# ========================================
# HELPER FUNCTIONS
# ========================================

def get_ship_points(ship_data):
    """Get points from ship data (supports both formats)"""
    if isinstance(ship_data, dict):
        return ship_data.get("points", 0)
    return ship_data


def get_ship_class(ship_data):
    """Get class from ship data (supports both formats)"""
    if isinstance(ship_data, dict):
        return ship_data.get("class", "Other")
    return "Other"


def parse_ship_list(ships_string: str) -> List[str]:
    """Parse ship list from various formats (comma, newline, space separated)"""
    ships_string = ships_string.strip()

    # Try newline separation first
    if '\n' in ships_string:
        ships = [s.strip() for s in ships_string.split('\n') if s.strip()]
    # Try comma separation
    elif ',' in ships_string:
        ships = [s.strip() for s in ships_string.split(',') if s.strip()]
    # Try space separation
    else:
        ships = [s.strip() for s in ships_string.split() if s.strip()]

    return ships

# ========================================
# VALIDATE LINEUP INTERNAL
# ========================================

async def validate_lineup_internal(interaction: Interaction, tournament_name: str, ships_string: str):
    """Internal function to validate lineup (used by modal and command)"""
    try:
        # Parsa ships
        ships = parse_ship_list(ships_string)

        if not ships:
            await interaction.response.send_message("❌ No ships provided", ephemeral=True)
            return

        # Get tournament
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()

        tournament = next(
            (t for t in tournaments_list if
             (t.get("full_name") or t.get("fullname") or t.get("name", "")).lower() == tournament_name.lower() or
             (t.get("short_name", "")).lower() == tournament_name.lower()),
            None
        )

        if not tournament:
            await interaction.followup.send(f"❌ Tournament **{tournament_name}** not found", ephemeral=True)
            return

        preset_name = tournament.get("fleet_preset")
        if not preset_name:
            await interaction.followup.send(
                f"❌ Tournament **{tournament_name}** does not have a fleet preset assigned",
                ephemeral=True
            )
            return

        # Load fresh data
        presets_list = get_presets()
        preset = next((p for p in presets_list if p["name"].lower() == preset_name.lower()), None)

        if not preset:
            await interaction.followup.send(f"❌ Preset **{preset_name}** not found", ephemeral=True)
            return

        ship_tiers_list = get_ship_tiers()
        tier = next((t for t in ship_tiers_list if t["name"].lower() == preset["tier"].lower()), None)

        if not tier:
            await interaction.followup.send(f"❌ Tier **{preset['tier']}** not found", ephemeral=True)
            return

        # Validate ships
        valid_ships = []
        invalid_ships = []
        total_points = 0
        ship_details = []

        for ship in ships:
            # ✅ Enhanced matching with alias support
            actual_ship = find_ship_match(ship, tier["ships"])

            if actual_ship:
                ship_data = tier["ships"][actual_ship]
                points = get_ship_points(ship_data)
                ship_class = get_ship_class(ship_data)
                total_points += points
                valid_ships.append(actual_ship)
                ship_details.append({
                    "name": actual_ship,
                    "points": points,
                    "class": ship_class
                })
            else:
                invalid_ships.append(ship)

        # Check requirements
        errors = []
        warnings = []

        if len(valid_ships) < preset["required_ships"]:
            errors.append(f"Not enough ships: {len(valid_ships)}/{preset['required_ships']}")
        elif len(valid_ships) > preset["required_ships"]:
            warnings.append(f"Too many ships: {len(valid_ships)}/{preset['required_ships']}")

        if total_points > preset["point_budget"]:
            errors.append(f"Over budget: {total_points}/{preset['point_budget']} points")

        if invalid_ships:
            errors.append(f"Invalid ships: {', '.join(invalid_ships)}")

        # Check duplicates
        if not preset.get("allow_duplicates", True):
            duplicates = [ship for ship in set(valid_ships) if valid_ships.count(ship) > 1]
            if duplicates:
                errors.append(f"Duplicate ships not allowed: {', '.join(set(duplicates))}")

        # Build result embed
        if errors:
            embed = discord.Embed(
                title="❌ Lineup Validation Failed",
                description=f"**Tournament:** {tournament.get('full_name') or tournament.get('fullname') or tournament.get('name', 'Unknown')}\n**Preset:** {preset['name']}",
                color=discord.Color.red()
            )
        else:
            embed = discord.Embed(
                title="✅ Lineup Validation Passed!",
                description=f"**Tournament:** {tournament.get('full_name') or tournament.get('fullname') or tournament.get('name', 'Unknown')}\n**Preset:** {preset['name']}",
                color=discord.Color.green()
            )

        # Add stats
        embed.add_field(
            name="📊 Stats",
            value=(
                f"**Ships:** {len(valid_ships)}/{preset['required_ships']}\n"
                f"**Points:** {total_points}/{preset['point_budget']}\n"
                f"**Remaining:** {preset['point_budget'] - total_points} pts"
            ),
            inline=False
        )

        # Add errors
        if errors:
            embed.add_field(
                name="❌ Errors",
                value="\n".join([f"• {err}" for err in errors]),
                inline=False
            )

        # Add warnings
        if warnings:
            embed.add_field(
                name="⚠️ Warnings",
                value="\n".join([f"• warn" for warn in warnings]),
                inline=False
            )

        # Add ship list
        if valid_ships:
            sorted_ships = sorted(ship_details, key=lambda x: x["points"], reverse=True)
            ship_list = "\n".join([
                f"`{s['points']:2d}pts` {s['name']})"
                for s in sorted_ships
            ])

            if len(ship_list) > 1024:
                chunks = [sorted_ships[i:i + 10] for i in range(0, len(sorted_ships), 10)]
                for idx, chunk in enumerate(chunks):
                    chunk_list = "\n".join([
                        f"`{s['points']:2d}pts` {s['name']})"
                        for s in chunk
                    ])
                    embed.add_field(
                        name=f"🚢 Ships (Part {idx + 1})",
                        value=chunk_list,
                        inline=False
                    )
            else:
                embed.add_field(
                    name="🚢 Valid Ships",
                    value=ship_list,
                    inline=False
                )

        await interaction.followup.send(embed=embed, ephemeral=False)

    except Exception as e:
        bot_logger.error(f"Error in validate_lineup_internal: {e}", exc_info=True)
        try:
            await interaction.followup.send(f"❌ An error occurred: {str(e)}", ephemeral=True)
        except:
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)

# ========================================
# ENHANCED TOURNAMENT SELECTOR VIEW
# ========================================

class TournamentSelect(ui.Select):
    """Select menu for choosing a tournament"""

    def __init__(self, tournaments_list, parent_view):
        options = []

        if tournaments_list:
            options = [
                discord.SelectOption(
                    label=t.get("full_name") or t.get("fullname") or t.get("name", "Unknown"),
                    value=t.get("full_name") or t.get("fullname") or t.get("name", "Unknown"),
                    description=f"Preset: {t.get('fleet_preset', 'No preset assigned')}"
                )
                for t in tournaments_list
            ]
        else:
            options = [discord.SelectOption(label="No tournaments available", value="none", description="")]

        super().__init__(
            placeholder="Select a tournament...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="tournament_selector"
        )

        self.tournaments_list = tournaments_list
        self.parent_view = parent_view

    async def callback(self, interaction: Interaction):
        try:
            selected_tournament = self.values[0]
            if selected_tournament == "none":
                await interaction.response.send_message("❌ No tournaments available", ephemeral=True)
                return

            tournament_obj = next(
                (t for t in self.tournaments_list if
                 (t.get("full_name") or t.get("fullname") or t.get("name", "Unknown")) == selected_tournament),
                None
            )

            if not tournament_obj:
                await interaction.response.send_message("❌ Tournament not found", ephemeral=True)
                return

            # Store tournament in parent view
            self.parent_view.selected_tournament = tournament_obj

            preset_name = tournament_obj.get("fleet_preset")
            if not preset_name:
                await interaction.response.send_message(
                    f"❌ Tournament **{selected_tournament}** does not have a fleet preset assigned.\n"
                    f"Use `/assignpreset` to assign one first.",
                    ephemeral=True
                )
                return

            # ✅ Load fresh data
            current_presets = get_presets()
            preset = next((p for p in current_presets if p["name"].lower() == preset_name.lower()), None)

            if not preset:
                await interaction.response.send_message(
                    f"❌ Preset **{preset_name}** not found.\n"
                    f"Available presets: {', '.join([p['name'] for p in current_presets]) if current_presets else 'None'}",
                    ephemeral=True
                )
                return

            # ✅ NEW: Show action buttons instead of opening modal immediately
            tournament_name = (
                tournament_obj.get("full_name") or
                tournament_obj.get("fullname") or
                tournament_obj.get("name", "Unknown")
            )

            preset_info_text = (
                f"**Preset:** {preset['name']}\n"
                f"**Budget:** {preset['point_budget']} points\n"
                f"**Required Ships:** {preset['required_ships']}"
            )

            embed = discord.Embed(
                title=f"🏆 {tournament_name}",
                description=preset_info_text,
                color=discord.Color.blue()
            )

            # Create new view with action buttons
            new_view = ImprovedValidateLineupView(
                self.parent_view.tournaments_list,
                selected_tournament=tournament_obj
            )

            await interaction.response.edit_message(embed=embed, view=new_view)

        except Exception as e:
            bot_logger.error(f"Error in TournamentSelect callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)
            except:
                await interaction.followup.send(f"❌ An error occurred: {str(e)}", ephemeral=True)

class ImprovedValidateLineupView(ui.View):
    """Improved view with persistent tournament selection and better UX"""

    def __init__(self, tournaments_list, selected_tournament=None):
        super().__init__(timeout=600)  # 10 minute timeout
        self.tournaments_list = tournaments_list
        self.selected_tournament = selected_tournament

        # If tournament already selected, skip dropdown
        if selected_tournament:
            self._setup_action_buttons()
        else:
            # Add tournament selector
            self.add_item(TournamentSelect(tournaments_list, self))
            self._add_helper_buttons()

    def _setup_action_buttons(self):
        """Setup buttons when tournament is already selected"""
        # Add "Enter Lineup" button
        enter_lineup_btn = Button(
            label="✏️ Enter Lineup",
            style=discord.ButtonStyle.primary,
            custom_id="enter_lineup",
            row=0
        )
        enter_lineup_btn.callback = self.enter_lineup_callback
        self.add_item(enter_lineup_btn)

        # Add "View Ships" button
        view_ships_btn = Button(
            label="📋 View Ships",
            style=discord.ButtonStyle.secondary,
            custom_id="view_ships",
            row=0
        )
        view_ships_btn.callback = self.view_ships_callback
        self.add_item(view_ships_btn)

        # Add "Change Tournament" button
        change_tournament_btn = Button(
            label="🔄 Change Tournament",
            style=discord.ButtonStyle.secondary,
            custom_id="change_tournament",
            row=0
        )
        change_tournament_btn.callback = self.change_tournament_callback
        self.add_item(change_tournament_btn)

        # Add "Show Example" button
        example_btn = Button(
            label="💡 Example",
            style=discord.ButtonStyle.secondary,
            custom_id="show_example",
            row=1
        )
        example_btn.callback = self.show_example_callback
        self.add_item(example_btn)

    def _add_helper_buttons(self):
        """Add helper buttons when no tournament selected yet"""
        # These are similar to your existing helper buttons but in a row
        pass

    async def enter_lineup_callback(self, interaction: Interaction):
        """Open modal to enter lineup"""
        try:
            preset_name = self.selected_tournament.get("fleet_preset")
            if not preset_name:
                await interaction.response.send_message(
                    "❌ This tournament doesn't have a preset assigned.",
                    ephemeral=True
                )
                return

            # Load preset info
            presets_list = get_presets()
            preset = next((p for p in presets_list if p["name"].lower() == preset_name.lower()), None)

            if not preset:
                await interaction.response.send_message(
                    f"❌ Preset **{preset_name}** not found.",
                    ephemeral=True
                )
                return

            preset_info = {
                "budget": preset["point_budget"],
                "required": preset["required_ships"],
                "tier": preset["tier"]
            }

            tournament_name = (
                self.selected_tournament.get("full_name") or
                self.selected_tournament.get("fullname") or
                self.selected_tournament.get("name", "Unknown")
            )

            await interaction.response.send_modal(
                ImprovedShipsInputModal(tournament_name, preset_info, self)
            )

        except Exception as e:
            bot_logger.error(f"Error in enter_lineup_callback: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )

    async def view_ships_callback(self, interaction: Interaction):
        """Show available ships for selected tournament"""
        try:
            await interaction.response.defer(ephemeral=True)

            preset_name = self.selected_tournament.get("fleet_preset")
            presets_list = get_presets()
            preset = next((p for p in presets_list if p["name"].lower() == preset_name.lower()), None)

            if not preset:
                await interaction.followup.send("❌ Preset not found.", ephemeral=True)
                return

            ship_tiers_list = get_ship_tiers()
            tier = next((t for t in ship_tiers_list if t["name"].lower() == preset["tier"].lower()), None)

            if not tier:
                await interaction.followup.send("❌ Tier not found.", ephemeral=True)
                return

            tournament_name = (
                self.selected_tournament.get("full_name") or
                self.selected_tournament.get("fullname") or
                self.selected_tournament.get("name", "Unknown")
            )

            embed = discord.Embed(
                title=f"🚢 Available Ships - {tournament_name}",
                description=(
                    f"**Preset:** {preset['name']}\n"
                    f"**Tier:** {tier['name']}\n"
                    f"**Budget:** {preset['point_budget']} points | **Required:** {preset['required_ships']} ships\n"
                    f"━━━━━━━━━━━━━━━━━━━━"
                ),
                color=discord.Color.blue()
            )

            sorted_ships = sorted(
                tier["ships"].items(),
                key=lambda x: get_ship_points(x[1]),
                reverse=True
            )

            ships_per_field = 15
            for i in range(0, len(sorted_ships), ships_per_field):
                chunk = sorted_ships[i:i + ships_per_field]
                field_name = (
                    f"Ships ({i + 1}-{min(i + ships_per_field, len(sorted_ships))})"
                    if len(sorted_ships) > ships_per_field else "Available Ships"
                )
                ship_list = "\n".join([
                    f"`{get_ship_points(points):2d}pts` {ship}"
                    for ship, points in chunk
                ])
                embed.add_field(name=field_name, value=ship_list, inline=True)

            embed.set_footer(text=f"Total: {len(sorted_ships)} ships | Use these exact names in your lineup")

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error in view_ships_callback: {e}", exc_info=True)
            await interaction.followup.send(f"❌ An error occurred: {str(e)}", ephemeral=True)

    async def change_tournament_callback(self, interaction: Interaction):
        """Allow user to change tournament"""
        try:
            # Create new view with tournament selector
            new_view = ImprovedValidateLineupView(self.tournaments_list)

            embed = discord.Embed(
                title="🏆 Select Tournament",
                description="Choose a tournament from the dropdown below:",
                color=discord.Color.blue()
            )

            await interaction.response.edit_message(embed=embed, view=new_view)

        except Exception as e:
            bot_logger.error(f"Error in change_tournament_callback: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )

    async def show_example_callback(self, interaction: Interaction):
        """Show example lineup format"""
        example = discord.Embed(
            title="📝 Lineup Format Examples",
            description="You can enter ships in any of these formats:",
            color=discord.Color.blue()
        )

        example.add_field(
            name="✅ Option 1: One per line",
            value="```\nYamato\nMontana\nGearing```",
            inline=False
        )

        example.add_field(
            name="✅ Option 2: Comma separated",
            value="```Yamato, Montana, Gearing```",
            inline=False
        )

        example.add_field(
            name="✅ Option 3: Space separated",
            value="```Yamato Montana Gearing```",
            inline=False
        )

        example.add_field(
            name="Important!",
            value=(
                "• Ship names are **case-insensitive**\n"
                "• **Accents don't matter** (Zaō = Zao)\n"
                "• Extra spaces are ignored\n"
                "• Use `View Ships` button to get exact ship names\n"
            ),
            inline=False
        )

        await interaction.response.send_message(embed=example, ephemeral=True)

class ImprovedShipsInputModal(Modal):
    """Improved modal that maintains parent view reference"""

    def __init__(self, tournament_name: str, preset_info: dict, parent_view: ImprovedValidateLineupView):
        title = f"Lineup: {tournament_name[:30]}"
        super().__init__(title=title)
        self.tournament_name = tournament_name
        self.preset_info = preset_info
        self.parent_view = parent_view

        self.ships_input = TextInput(
            label=f"Ships (Budget: {preset_info['budget']}pts | Need: {preset_info['required']})",
            placeholder="Enter ships (comma or line-separated)\ne.g., Yamato, Montana, Gearing, Des Moines...",
            style=TextStyle.paragraph,
            max_length=2000,
            required=True
        )
        self.add_item(self.ships_input)

    async def on_submit(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=False)
        await validate_lineup_with_retry_button(
            interaction,
            self.tournament_name,
            self.ships_input.value,
            self.parent_view
        )


async def validate_lineup_with_retry_button(
    interaction: Interaction,
    tournament_name: str,
    ships_string: str,
    parent_view: ImprovedValidateLineupView
):
    """
    Enhanced validation that includes a retry button after results.
    This is the key improvement - user can validate again without reselecting tournament!
    """
    try:
        # Parse ships
        ships = parse_ship_list(ships_string)
        if not ships:
            await interaction.followup.send("❌ No ships provided", ephemeral=True)
            return

        # Get tournament and validate (same as existing code)
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()
        tournament = next(
            (t for t in tournaments_list if
             (t.get("full_name") or t.get("fullname") or t.get("name", "")).lower() == tournament_name.lower() or
             (t.get("short_name", "")).lower() == tournament_name.lower()),
            None
        )

        if not tournament:
            await interaction.followup.send(f"❌ Tournament **{tournament_name}** not found", ephemeral=True)
            return

        preset_name = tournament.get("fleet_preset")
        if not preset_name:
            await interaction.followup.send(
                f"❌ Tournament **{tournament_name}** does not have a fleet preset assigned",
                ephemeral=True
            )
            return

        presets_list = get_presets()
        preset = next((p for p in presets_list if p["name"].lower() == preset_name.lower()), None)

        if not preset:
            await interaction.followup.send(f"❌ Preset **{preset_name}** not found", ephemeral=True)
            return

        ship_tiers_list = get_ship_tiers()
        tier = next((t for t in ship_tiers_list if t["name"].lower() == preset["tier"].lower()), None)

        if not tier:
            await interaction.followup.send(f"❌ Tier **{preset['tier']}** not found", ephemeral=True)
            return

        # Validate ships (same logic as before)
        valid_ships = []
        invalid_ships = []
        total_points = 0
        ship_details = []

        for ship in ships:
            # ✅ Enhanced matching with alias support
            actual_ship = find_ship_match(ship, tier["ships"])

            if actual_ship:
                ship_data = tier["ships"][actual_ship]
                points = get_ship_points(ship_data)
                ship_class = get_ship_class(ship_data)
                total_points += points
                valid_ships.append(actual_ship)
                ship_details.append({
                    "name": actual_ship,
                    "points": points,
                    "class": ship_class
                })
            else:
                invalid_ships.append(ship)

        # Check requirements
        errors = []
        warnings = []

        if len(valid_ships) < preset["required_ships"]:
            errors.append(f"Not enough ships: {len(valid_ships)}/{preset['required_ships']}")
        elif len(valid_ships) > preset["required_ships"]:
            warnings.append(f"Too many ships: {len(valid_ships)}/{preset['required_ships']}")

        if total_points > preset["point_budget"]:
            errors.append(f"Over budget: {total_points}/{preset['point_budget']} points")

        if invalid_ships:
            errors.append(f"Invalid ships: {', '.join(invalid_ships)}")

        if not preset.get("allow_duplicates", True):
            duplicates = [ship for ship in set(valid_ships) if valid_ships.count(ship) > 1]
            if duplicates:
                errors.append(f"Duplicate ships not allowed: {', '.join(set(duplicates))}")

        # Build IMPROVED result embed with better visuals
        if errors:
            embed = discord.Embed(
                title="❌ Lineup Validation Failed",
                description=f"**Tournament:** {tournament.get('full_name') or tournament.get('fullname') or tournament.get('name', 'Unknown')}\n**Preset:** {preset['name']}",
                color=discord.Color.red()
            )
        else:
            embed = discord.Embed(
                title="✅ Lineup Validation Passed!",
                description=f"**Tournament:** {tournament.get('full_name') or tournament.get('fullname') or tournament.get('name', 'Unknown')}\n**Preset:** {preset['name']}",
                color=discord.Color.green()
            )

        # Add stats with emojis
        remaining = preset["point_budget"] - total_points
        budget_bar = create_budget_bar(total_points, preset["point_budget"])

        embed.add_field(
            name="📊 Stats",
            value=(
                f"**Ships:** {len(valid_ships)}/{preset['required_ships']}\n"
                f"**Points:** {total_points}/{preset['point_budget']}\n"
                f"**Remaining:** {remaining} pts\n"
                f"{budget_bar}"
            ),
            inline=False
        )

        if errors:
            embed.add_field(
                name="❌ Errors",
                value="\n".join([f"• {err}" for err in errors]),
                inline=False
            )

        if warnings:
            embed.add_field(
                name="⚠️ Warnings",
                value="\n".join([f"• warn" for warn in warnings]),
                inline=False
            )

        if valid_ships:
            sorted_ships = sorted(ship_details, key=lambda x: x["points"], reverse=True)
            ship_list = "\n".join([
                f"`{s['points']:2d}pts` {s['name']}"
                for s in sorted_ships[:15]  # Show first 15
            ])

            if len(sorted_ships) > 15:
                ship_list += f"\n*... and {len(sorted_ships) - 15} more*"

            embed.add_field(
                name="🚢 Valid Ships",
                value=ship_list if ship_list else "None",
                inline=False
            )

        # ✨ THE KEY IMPROVEMENT: Add action buttons after validation
        action_view = ImprovedValidateLineupView(
            tournaments_list=[tournament],
            selected_tournament=parent_view.selected_tournament
        )

        await interaction.followup.send(embed=embed, view=action_view, ephemeral=False)

    except Exception as e:
        bot_logger.error(f"Error in validate_lineup_with_retry_button: {e}", exc_info=True)
        await interaction.followup.send(f"❌ An error occurred: {str(e)}", ephemeral=True)


def create_budget_bar(used: int, total: int, length: int = 20) -> str:
    """Create a visual progress bar for budget usage"""
    percentage = min(used / total, 1.0)
    filled = int(length * percentage)
    empty = length - filled

    if percentage <= 0.7:
        bar = "🟩" * filled + "⬜" * empty
    elif percentage <= 0.9:
        bar = "🟨" * filled + "⬜" * empty
    else:
        bar = "🟥" * filled + "⬜" * empty

    return f"{bar} {int(percentage * 100)}%"
# ========================================
# INTERACTIVE SHIP SELECTOR
# ========================================

class ShipSelectorView(ui.View):
    """Interactive ship picker with checkboxes and live budget tracking - WITH DUPLICATE SUPPORT"""

    def __init__(self, tournament_obj: dict, preset: dict, tier: dict, user_id: int):
        super().__init__(timeout=300)
        self.tournament_obj = tournament_obj
        self.preset = preset
        self.tier = tier
        self.user_id = user_id

        self.selected_ships_count = {}
        self.current_points = 0

        sorted_ships = sorted(tier["ships"].items(), key=lambda x: get_ship_points(x[1]), reverse=True)
        self.ship_chunks = [sorted_ships[i:i + 20] for i in range(0, len(sorted_ships), 20)]
        self.current_chunk = 0

        self.update_ship_select()

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ This selector is not for you!", ephemeral=True)
            return False
        return True

    def get_total_ship_count(self) -> int:
        """Get total number of ships (counting duplicates)"""
        return sum(self.selected_ships_count.values())

    def get_ship_list(self) -> List[str]:
        """Get flat list of ships (with duplicates)"""
        ships = []
        for ship_name, count in self.selected_ships_count.items():
            ships.extend([ship_name] * count)
        return ships

    def update_ship_select(self):
        """Update the ship selection menu"""
        self.clear_items()

        current_chunk_ships = self.ship_chunks[self.current_chunk]

        options = []
        for ship, ship_data in current_chunk_ships:
            points = get_ship_points(ship_data)
            ship_class = get_ship_class(ship_data)
            current_count = self.selected_ships_count.get(ship, 0)

            count_indicator = f" (x{current_count})" if current_count > 0 else ""

            options.append(
                discord.SelectOption(
                    label=f"{ship}{count_indicator}",
                    value=ship,
                    description=f"{points}pts | {ship_class} | Total: {self.current_points + points}/{self.preset['point_budget']}",
                    default=current_count > 0
                )
            )

        total_ships = self.get_total_ship_count()

        ship_select = ui.Select(
            placeholder=f"Select ships ({total_ships}/{self.preset['required_ships']}) - Page {self.current_chunk + 1}/{len(self.ship_chunks)}",
            min_values=0,
            max_values=len(options),
            options=options,
            custom_id=f"ship_selector_page_{self.current_chunk}"
        )

        ship_select.callback = self.ship_select_callback
        self.add_item(ship_select)

        if len(self.ship_chunks) > 1:
            prev_button = ui.Button(
                label="◀ Previous",
                style=discord.ButtonStyle.secondary,
                disabled=self.current_chunk == 0,
                row=1
            )
            prev_button.callback = self.prev_page
            self.add_item(prev_button)

            page_indicator = ui.Button(
                label=f"Page {self.current_chunk + 1}/{len(self.ship_chunks)}",
                style=discord.ButtonStyle.secondary,
                disabled=True,
                row=1
            )
            self.add_item(page_indicator)

            next_button = ui.Button(
                label="Next ▶",
                style=discord.ButtonStyle.secondary,
                disabled=self.current_chunk >= len(self.ship_chunks) - 1,
                row=1
            )
            next_button.callback = self.next_page
            self.add_item(next_button)

        if self.preset.get('allow_duplicates', False):
            add_dup_button = ui.Button(
                label="➕ Add Duplicate",
                style=discord.ButtonStyle.primary,
                disabled=len(self.selected_ships_count) == 0,
                row=2
            )
            add_dup_button.callback = self.add_duplicate_callback
            self.add_item(add_dup_button)

            remove_dup_button = ui.Button(
                label="➖ Remove Duplicate",
                style=discord.ButtonStyle.secondary,
                disabled=len(self.selected_ships_count) == 0,
                row=2
            )
            remove_dup_button.callback = self.remove_duplicate_callback
            self.add_item(remove_dup_button)

        validate_button = ui.Button(
            label=f"✅ Validate Lineup ({total_ships} ships)",
            style=discord.ButtonStyle.success,
            disabled=total_ships == 0,
            row=3
        )
        validate_button.callback = self.validate_callback
        self.add_item(validate_button)

        clear_button = ui.Button(
            label="🗑️ Clear All",
            style=discord.ButtonStyle.danger,
            disabled=len(self.selected_ships_count) == 0,
            row=3
        )
        clear_button.callback = self.clear_callback
        self.add_item(clear_button)

    async def ship_select_callback(self, interaction: Interaction):
        """Handle ship selection"""
        select = [x for x in self.children if isinstance(x, ui.Select)][0]

        current_page_selected = select.values
        current_page_ships = [ship for ship, ship_data in self.ship_chunks[self.current_chunk]]

        for ship in current_page_ships:
            if ship not in current_page_selected and ship in self.selected_ships_count:
                del self.selected_ships_count[ship]

        for ship in current_page_selected:
            if ship not in self.selected_ships_count:
                self.selected_ships_count[ship] = 1

        self.current_points = 0
        for ship, count in self.selected_ships_count.items():
            ship_data = self.tier["ships"][ship]
            points = get_ship_points(ship_data)
            self.current_points += points * count

        self.update_ship_select()
        await self.send_status_update(interaction)

    async def add_duplicate_callback(self, interaction: Interaction):
        """Show modal to add duplicates of a ship"""
        if not self.selected_ships_count:
            await interaction.response.send_message("❌ No ships selected yet!", ephemeral=True)
            return

        modal = AddDuplicateModal(self)
        await interaction.response.send_modal(modal)

    async def remove_duplicate_callback(self, interaction: Interaction):
        """Show modal to remove duplicates of a ship"""
        if not self.selected_ships_count:
            await interaction.response.send_message("❌ No ships selected yet!", ephemeral=True)
            return

        modal = RemoveDuplicateModal(self)
        await interaction.response.send_modal(modal)

    async def send_status_update(self, interaction: Interaction):
        """Send status embed showing current selection"""
        total_ships = self.get_total_ship_count()

        status = discord.Embed(
            title=f"📊 Current Selection",
            color=discord.Color.blue() if self.current_points <= self.preset['point_budget'] else discord.Color.red()
        )

        status.add_field(
            name="Ships Selected",
            value=f"{total_ships}/{self.preset['required_ships']}",
            inline=True
        )

        status.add_field(
            name="Points Used",
            value=f"{self.current_points}/{self.preset['point_budget']}",
            inline=True
        )

        remaining = self.preset['point_budget'] - self.current_points
        status.add_field(
            name="Remaining",
            value=f"{remaining} pts {'⚠️' if remaining < 0 else '✅'}",
            inline=True
        )

        if self.selected_ships_count:
            sorted_selection = sorted(
                self.selected_ships_count.items(),
                key=lambda x: get_ship_points(self.tier["ships"][x[0]]),
                reverse=True
            )

            ship_list_lines = []
            for ship, count in sorted_selection:
                ship_data = self.tier["ships"][ship]
                points = get_ship_points(ship_data)
                total_points = points * count

                if count > 1:
                    ship_list_lines.append(f"`{total_points:3d}pts` {ship} **x{count}** ({points}pts each)")
                else:
                    ship_list_lines.append(f"`{points:3d}pts` {ship}")

            ship_list = "\n".join(ship_list_lines)

            if len(ship_list) > 1024:
                chunks = [sorted_selection[i:i + 8] for i in range(0, len(sorted_selection), 8)]
                for idx, chunk in enumerate(chunks):
                    chunk_lines = []
                    for ship, count in chunk:
                        ship_data = self.tier["ships"][ship]
                        points = get_ship_points(ship_data)
                        total_points = points * count

                        if count > 1:
                            chunk_lines.append(f"`{total_points:3d}pts` {ship} **x{count}**")
                        else:
                            chunk_lines.append(f"`{points:3d}pts` {ship}")

                    status.add_field(
                        name=f"Selected Ships (Part {idx + 1})",
                        value="\n".join(chunk_lines),
                        inline=False
                    )
            else:
                status.add_field(
                    name="Selected Ships",
                    value=ship_list,
                    inline=False
                )

        if self.preset.get('allow_duplicates', False):
            status.set_footer(text="Use ➕/➖ buttons to add/remove duplicate ships")

        await interaction.response.edit_message(embed=status, view=self)

    async def prev_page(self, interaction: Interaction):
        """Go to previous page"""
        if self.current_chunk > 0:
            self.current_chunk -= 1
            self.update_ship_select()
            await interaction.response.edit_message(view=self)
        else:
            await interaction.response.defer()

    async def next_page(self, interaction: Interaction):
        """Go to next page"""
        if self.current_chunk < len(self.ship_chunks) - 1:
            self.current_chunk += 1
            self.update_ship_select()
            await interaction.response.edit_message(view=self)
        else:
            await interaction.response.defer()

    async def validate_callback(self, interaction: Interaction):
        """Validate the selected lineup"""
        await interaction.response.defer(ephemeral=False)

        ships_list = self.get_ship_list()
        ships_string = ", ".join(ships_list)

        tournament_name = self.tournament_obj.get("full_name") or self.tournament_obj.get(
            "fullname") or self.tournament_obj.get("name", "Unknown")

        await validate_lineup_internal(interaction, tournament_name, ships_string)

    async def clear_callback(self, interaction: Interaction):
        """Clear all selections"""
        self.selected_ships_count = {}
        self.current_points = 0
        self.current_chunk = 0
        self.update_ship_select()

        await interaction.response.edit_message(
            content="🗑️ Selection cleared! Choose your ships again.",
            view=self
        )


class AddDuplicateModal(Modal, title="Add Duplicate Ship"):
    """Modal to add duplicate of a ship"""

    def __init__(self, parent_view: 'ShipSelectorView'):
        super().__init__()
        self.parent_view = parent_view

        self.ship_name = TextInput(
            label="Ship Name",
            placeholder="Enter exact ship name to duplicate",
            max_length=100
        )
        self.count = TextInput(
            label="How many to add?",
            placeholder="e.g., 1 or 2",
            default="1",
            max_length=2
        )

        self.add_item(self.ship_name)
        self.add_item(self.count)

    async def on_submit(self, interaction: Interaction):
        ship = self.ship_name.value.strip()

        try:
            add_count = int(self.count.value.strip())
            if add_count <= 0:
                await interaction.response.send_message("❌ Count must be positive!", ephemeral=True)
                return
        except ValueError:
            await interaction.response.send_message("❌ Invalid count!", ephemeral=True)
            return

        selected_ships_dict = {s: None for s in self.parent_view.selected_ships_count.keys()}
        actual_ship = find_ship_match(ship, selected_ships_dict)

        if not actual_ship:
            await interaction.response.send_message(
                f"❌ '{ship}' is not in your current selection!\n"
                f"Selected ships: {', '.join(self.parent_view.selected_ships_count.keys())}",
                ephemeral=True
            )
            return

        # Add duplicates
        self.parent_view.selected_ships_count[actual_ship] += add_count

        # Recalculate points
        self.parent_view.current_points = 0
        for ship_name, count in self.parent_view.selected_ships_count.items():
            ship_data = self.parent_view.tier["ships"][ship_name]
            points = get_ship_points(ship_data)
            self.parent_view.current_points += points * count

        self.parent_view.update_ship_select()
        await self.parent_view.send_status_update(interaction)

class RemoveDuplicateModal(Modal, title="Remove Duplicate Ship"):
    """Modal to remove duplicate of a ship"""

    def __init__(self, parent_view: 'ShipSelectorView'):
        super().__init__()
        self.parent_view = parent_view

        self.ship_name = TextInput(
            label="Ship Name",
            placeholder="Enter exact ship name to remove",
            max_length=100
        )
        self.count = TextInput(
            label="How many to remove?",
            placeholder="e.g., 1 or 2",
            default="1",
            max_length=2
        )

        self.add_item(self.ship_name)
        self.add_item(self.count)

    async def on_submit(self, interaction: Interaction):
        ship = self.ship_name.value.strip()

        try:
            remove_count = int(self.count.value.strip())
            if remove_count <= 0:
                await interaction.response.send_message("❌ Count must be positive!", ephemeral=True)
                return
        except ValueError:
            await interaction.response.send_message("❌ Invalid count!", ephemeral=True)
            return

        selected_ships_dict = {s: None for s in self.parent_view.selected_ships_count.keys()}
        actual_ship = find_ship_match(ship, selected_ships_dict)

        if not actual_ship:
            await interaction.response.send_message(
                f"❌ '{ship}' is not in your current selection!",
                ephemeral=True
            )
            return

        # Remove duplicates
        current_count = self.parent_view.selected_ships_count[actual_ship]
        if remove_count >= current_count:
            del self.parent_view.selected_ships_count[actual_ship]
        else:
            self.parent_view.selected_ships_count[actual_ship] -= remove_count

        # Recalculate points
        self.parent_view.current_points = 0
        for ship_name, count in self.parent_view.selected_ships_count.items():
            ship_data = self.parent_view.tier["ships"][ship_name]
            points = get_ship_points(ship_data)
            self.parent_view.current_points += points * count

        self.parent_view.update_ship_select()
        await self.parent_view.send_status_update(interaction)

# ========================================
# BULK SHIP IMPORT
# ========================================

class BulkShipImportModal(Modal, title="Bulk Import Ships"):
    """Modal to bulk import ships to a tier"""

    def __init__(self, tier_name: str):
        super().__init__()
        self.tier_name = tier_name

        self.ships_input = TextInput(
            label="Ships (Format: Name : Points : Class)",
            placeholder="USS Iowa : 17 : Battleship\nUSS Montana : 19 : Battleship\nDes Moines : 16 : Cruiser",
            style=TextStyle.paragraph,
            max_length=4000
        )

        self.add_item(self.ships_input)

    async def on_submit(self, interaction: Interaction):
        try:
            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier = next((t for t in ship_tiers_list if t["name"].lower() == self.tier_name.lower()), None)

            if not tier:
                await interaction.response.send_message("❌ Tier not found", ephemeral=True)
                return

            lines = [line.strip() for line in self.ships_input.value.split('\n') if line.strip()]

            successful_imports = 0
            failed_imports = []
            duplicate_ships = []

            for line in lines:
                try:
                    if ':' not in line:
                        failed_imports.append(f"❌ {line} (missing colon separator)")
                        continue

                    parts = [p.strip() for p in line.split(':')]

                    if len(parts) == 2:
                        ship_name, points_str = parts
                        ship_class = "Other"
                    elif len(parts) == 3:
                        ship_name, points_str, ship_class = parts
                    else:
                        failed_imports.append(f"❌ {line} (invalid format)")
                        continue

                    if not ship_name or not points_str:
                        failed_imports.append(f"❌ {line} (empty ship name or points)")
                        continue

                    points = int(points_str)

                    if points <= 0:
                        failed_imports.append(f"❌ {ship_name} (points must be > 0)")
                        continue

                    if ship_name in tier["ships"]:
                        old_ship = tier["ships"][ship_name]
                        old_points = old_ship if isinstance(old_ship, int) else old_ship.get("points", 0)
                        duplicate_ships.append(f"⚠️ {ship_name} (already exists with {old_points} points)")
                        continue

                    tier["ships"][ship_name] = {
                        "points": points,
                        "class": ship_class
                    }

                    successful_imports += 1

                except ValueError:
                    failed_imports.append(f"❌ {line} (invalid points value)")
                except Exception as e:
                    failed_imports.append(f"❌ {line} (error: {str(e)})")

            if successful_imports > 0:
                # ✅ Save directly - NO GLOBALS
                save_ship_tiers(ship_tiers_list)

            embed = discord.Embed(
                title="🚢 Bulk Ship Import Results",
                color=discord.Color.blue()
            )

            embed.add_field(
                name="✅ Successful Imports",
                value=f"{successful_imports} ships added to **{self.tier_name}**",
                inline=False
            )

            if duplicate_ships:
                embed.add_field(
                    name="⚠️ Duplicates Skipped",
                    value="\n".join(duplicate_ships[:10]) + (
                        f"\n... and {len(duplicate_ships) - 10} more" if len(duplicate_ships) > 10 else ""),
                    inline=False
                )

            if failed_imports:
                embed.add_field(
                    name="❌ Failed Imports",
                    value="\n".join(failed_imports[:10]) + (
                        f"\n... and {len(failed_imports) - 10} more" if len(failed_imports) > 10 else ""),
                    inline=False
                )

            embed.set_footer(text=f"Total in tier now: {len(tier['ships'])} ships")
            embed.add_field(
                name="💡 Format Help",
                value="Use: `Ship Name : Points : Class` or `Ship Name : Points`",
                inline=False
            )

            await interaction.response.send_message(embed=embed, ephemeral=False)

            bot_logger.info(
                f"Bulk import to {self.tier_name}: {successful_imports} added, {len(duplicate_ships)} duplicates, {len(failed_imports)} failed")

        except Exception as e:
            bot_logger.error(f"Error in bulk import: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)

# ========================================
# AUTOCOMPLETE FUNCTIONS
# ========================================

async def tournament_autocomplete(interaction: Interaction, current: str) -> List[app_commands.Choice[str]]:
    """Autocomplete for tournament names"""
    try:
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()

        choices = [
            app_commands.Choice(
                name=t.get("full_name") or t.get("name", "Unknown"),
                value=t.get("short_name", "Unknown")
            )
            for t in tournaments_list
            if current.lower() in (t.get("short_name", "") or t.get("name", "")).lower()
        ]

        return choices[:25]
    except Exception as e:
        bot_logger.error(f"Tournament autocomplete error: {e}")
        return []


async def preset_autocomplete(interaction: Interaction, current: str) -> List[app_commands.Choice[str]]:
    """Autocomplete for preset names"""
    try:
        presets_list = get_presets()

        choices = [
            app_commands.Choice(name=p["name"], value=p["name"])
            for p in presets_list
            if current.lower() in p["name"].lower()
        ]

        return choices[:25]
    except Exception as e:
        bot_logger.error(f"Preset autocomplete error: {e}")
        return []


async def tier_autocomplete(interaction: Interaction, current: str) -> List[app_commands.Choice[str]]:
    """Autocomplete for tier names"""
    try:
        tiers_list = get_ship_tiers()

        choices = [
            app_commands.Choice(name=t["name"], value=t["name"])
            for t in tiers_list
            if current.lower() in t["name"].lower()
        ]

        return choices[:25]
    except Exception as e:
        bot_logger.error(f"Tier autocomplete error: {e}")
        return []


async def ship_autocomplete(interaction: Interaction, current: str) -> List[app_commands.Choice[str]]:
    """Autocomplete for ship names"""
    try:
        tier_name = interaction.namespace.tier

        ship_tiers_list = get_ship_tiers()
        tier = next((t for t in ship_tiers_list if t["name"].lower() == tier_name.lower()), None)

        if not tier:
            return []

        choices = [
            app_commands.Choice(name=ship, value=ship)
            for ship in tier["ships"].keys()
            if current.lower() in ship.lower()
        ]

        return choices[:25]
    except Exception as e:
        bot_logger.error(f"Ship autocomplete error: {e}")
        return []

# ========================================
# MODAL CLASSES
# ========================================

class EditShipValueModal(Modal, title="Edit Ship Value"):
    """Modal to edit a ship's point value"""

    def __init__(self, tier_name: str, ship_name: str, current_value: int):
        super().__init__()
        self.tier_name = tier_name
        self.ship_name = ship_name

        self.new_value = TextInput(
            label="New Point Value",
            placeholder=f"Current: {current_value}",
            default=str(current_value),
            min_length=1,
            max_length=3
        )

        self.add_item(self.new_value)

    async def on_submit(self, interaction: Interaction):
        try:
            new_points = int(self.new_value.value)

            if new_points <= 0:
                await interaction.response.send_message("❌ Point value must be greater than 0", ephemeral=True)
                return

            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier = next((t for t in ship_tiers_list if t["name"].lower() == self.tier_name.lower()), None)

            if not tier:
                await interaction.response.send_message("❌ Tier not found", ephemeral=True)
                return

            old_value = tier["ships"].get(self.ship_name)

            # Update with new format
            if isinstance(old_value, int):
                tier["ships"][self.ship_name] = {
                    "points": new_points,
                    "class": "Other"
                }
            else:
                tier["ships"][self.ship_name]["points"] = new_points

            # ✅ Save directly - NO GLOBALS
            save_ship_tiers(ship_tiers_list)

            old_points = old_value if isinstance(old_value, int) else old_value.get("points", 0)

            await interaction.response.send_message(
                f"✅ **{self.ship_name}** in **{self.tier_name}**: {old_points} → **{new_points}** points",
                ephemeral=False
            )

            bot_logger.info(f"Ship value updated: {self.ship_name} ({self.tier_name}): {old_points} → {new_points}")

        except ValueError:
            await interaction.response.send_message("❌ Point value must be a valid number", ephemeral=True)
        except Exception as e:
            bot_logger.error(f"Error in EditShipValueModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


class AddShipModal(Modal, title="Add New Ship"):
    """Modal to add a new ship to a tier"""

    def __init__(self, tier_name: str):
        super().__init__()
        self.tier_name = tier_name

        self.ship_name = TextInput(
            label="Ship Name",
            placeholder="e.g., USS North Carolina",
            max_length=50
        )

        self.points = TextInput(
            label="Point Value",
            placeholder="e.g., 18",
            max_length=3
        )

        self.ship_class = TextInput(
            label="Ship Class",
            placeholder="e.g., Battleship, Cruiser, Destroyer, Carrier",
            max_length=30,
            required=False
        )

        self.add_item(self.ship_name)
        self.add_item(self.points)
        self.add_item(self.ship_class)

    async def on_submit(self, interaction: Interaction):
        try:
            ship_name = self.ship_name.value.strip()
            points = int(self.points.value.strip())
            ship_class = self.ship_class.value.strip() if self.ship_class.value else "Other"

            if points <= 0:
                await interaction.response.send_message(
                    "❌ Point value must be greater than 0",
                    ephemeral=True
                )
                return

            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier = next((t for t in ship_tiers_list if t["name"].lower() == self.tier_name.lower()), None)

            if not tier:
                await interaction.response.send_message("❌ Tier not found", ephemeral=True)
                return

            if ship_name in tier["ships"]:
                await interaction.response.send_message(
                    f"❌ **{ship_name}** already exists in **{self.tier_name}**",
                    ephemeral=True
                )
                return

            tier["ships"][ship_name] = {
                "points": points,
                "class": ship_class
            }

            # ✅ Save directly - NO GLOBALS
            save_ship_tiers(ship_tiers_list)

            await interaction.response.send_message(
                f"✅ Added **{ship_name}** to **{self.tier_name}**\n"
                f"• Points: **{points}**\n"
                f"• Class: **{ship_class}**",
                ephemeral=False
            )

            bot_logger.info(f"Ship added: {ship_name} ({self.tier_name}): {points} points, {ship_class} class")

        except ValueError:
            await interaction.response.send_message(
                "❌ Point value must be a valid number",
                ephemeral=True
            )
        except Exception as e:
            bot_logger.error(f"Error in AddShipModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


class BulkEditShipClassModal(Modal, title="Bulk Edit Ship Classes"):
    """Modal to bulk edit ship classes"""

    def __init__(self, tier_name: str):
        super().__init__()
        self.tier_name = tier_name

        self.ships_input = TextInput(
            label="Ships (Format: Ship Name : Class)",
            placeholder="USS Iowa : Battleship\nUSS Montana : Battleship\nDes Moines : Cruiser",
            style=TextStyle.paragraph,
            max_length=4000
        )

        self.add_item(self.ships_input)

    async def on_submit(self, interaction: Interaction):
        try:
            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier = next((t for t in ship_tiers_list if t["name"].lower() == self.tier_name.lower()), None)

            if not tier:
                await interaction.response.send_message("❌ Tier not found", ephemeral=True)
                return

            lines = [line.strip() for line in self.ships_input.value.split('\n') if line.strip()]

            successful_updates = 0
            failed_updates = []
            not_found = []

            for line in lines:
                try:
                    if ':' not in line:
                        failed_updates.append(f"❌ {line} (missing colon separator)")
                        continue

                    parts = [p.strip() for p in line.split(':', 1)]

                    if len(parts) != 2:
                        failed_updates.append(f"❌ {line} (invalid format)")
                        continue

                    ship_name, ship_class = parts

                    if not ship_name or not ship_class:
                        failed_updates.append(f"❌ {line} (empty ship name or class)")
                        continue

                    if ship_name not in tier["ships"]:
                        not_found.append(f"⚠️ {ship_name} (not found in tier)")
                        continue

                    ship_data = tier["ships"][ship_name]

                    if isinstance(ship_data, int):
                        tier["ships"][ship_name] = {
                            "points": ship_data,
                            "class": ship_class
                        }
                    else:
                        ship_data["class"] = ship_class

                    successful_updates += 1

                except Exception as e:
                    failed_updates.append(f"❌ {line} (error: {str(e)})")

            if successful_updates > 0:
                # ✅ Save directly - NO GLOBALS
                save_ship_tiers(ship_tiers_list)

            embed = discord.Embed(
                title="🏷️ Bulk Ship Class Update Results",
                color=discord.Color.blue()
            )

            embed.add_field(
                name="✅ Successful Updates",
                value=f"{successful_updates} ship classes updated in **{self.tier_name}**",
                inline=False
            )

            if not_found:
                embed.add_field(
                    name="⚠️ Ships Not Found",
                    value="\n".join(not_found[:10]) + (
                        f"\n... and {len(not_found) - 10} more" if len(not_found) > 10 else ""),
                    inline=False
                )

            if failed_updates:
                embed.add_field(
                    name="❌ Failed Updates",
                    value="\n".join(failed_updates[:10]) + (
                        f"\n... and {len(failed_updates) - 10} more" if len(failed_updates) > 10 else ""),
                    inline=False
                )

            embed.add_field(
                name="💡 Format Help",
                value="Use: `Ship Name : Class`\nExample: `USS Iowa : Battleship`",
                inline=False
            )

            await interaction.response.send_message(embed=embed, ephemeral=False)

            bot_logger.info(
                f"Bulk class update to {self.tier_name}: {successful_updates} updated, {len(not_found)} not found, {len(failed_updates)} failed")

        except Exception as e:
            bot_logger.error(f"Error in bulk class update: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


class CreatePresetModal(Modal, title="Create Fleet Preset"):
    """Modal to create a new fleet preset"""

    def __init__(self):
        super().__init__()

        self.preset_name = TextInput(
            label="Preset Name",
            placeholder="e.g., All Stars '26",
            max_length=100
        )

        self.tier = TextInput(
            label="Ship Tier",
            placeholder="e.g., Legendary, Tier 8",
            max_length=50
        )

        self.team_size = TextInput(
            label="Team Size",
            placeholder="e.g., 9v9, 12v12",
            max_length=20
        )

        self.point_budget = TextInput(
            label="Point Budget",
            placeholder="e.g., 153",
            max_length=4
        )

        self.required_ships = TextInput(
            label="Required Ships",
            placeholder="e.g., 9",
            max_length=2
        )

        self.add_item(self.preset_name)
        self.add_item(self.tier)
        self.add_item(self.team_size)
        self.add_item(self.point_budget)
        self.add_item(self.required_ships)

    async def on_submit(self, interaction: Interaction):
        try:
            name = self.preset_name.value.strip()
            tier = self.tier.value.strip()
            team_size = self.team_size.value.strip()
            budget = int(self.point_budget.value.strip())
            required = int(self.required_ships.value.strip())

            if budget <= 0 or required <= 0:
                await interaction.response.send_message(
                    "❌ Budget and required ships must be positive numbers",
                    ephemeral=True
                )
                return

            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier_exists = any(t["name"].lower() == tier.lower() for t in ship_tiers_list)

            if not tier_exists:
                await interaction.response.send_message(
                    f"❌ Tier **{tier}** does not exist. Create it first using `/addshiptier`",
                    ephemeral=True
                )
                return

            presets_list = get_presets()

            if any(p["name"].lower() == name.lower() for p in presets_list):
                await interaction.response.send_message(
                    f"❌ Preset **{name}** already exists",
                    ephemeral=True
                )
                return

            preset = {
                "name": name,
                "tier": tier,
                "team_size": team_size,
                "point_budget": budget,
                "required_ships": required,
                "allow_duplicates": True,
                "created_by": str(interaction.user.id),
                "created_at": datetime.now().isoformat()
            }

            presets_list.append(preset)

            # ✅ Save directly - NO GLOBALS
            save_presets(presets_list)

            await interaction.response.send_message(
                f"✅ Preset **{name}** created!\n"
                f"• Tier: {tier}\n"
                f"• Team Size: {team_size}\n"
                f"• Budget: {budget} points\n"
                f"• Required Ships: {required}",
                ephemeral=False
            )

            bot_logger.info(f"Preset created: {name} by {interaction.user}")

        except ValueError:
            await interaction.response.send_message(
                "❌ Budget and required ships must be valid numbers",
                ephemeral=True
            )
        except Exception as e:
            bot_logger.error(f"Error in CreatePresetModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


class EditPresetModal(Modal, title="Edit Fleet Preset"):
    """✅ COMPLETELY REWRITTEN - NO GLOBALS"""

    def __init__(self, original_preset_name: str):
        super().__init__()

        # ✅ Load fresh - NO GLOBALS
        presets_list = get_presets()
        preset = next(
            (p for p in presets_list if p["name"].lower() == original_preset_name.lower()),
            None
        )

        if not preset:
            raise ValueError(f"Preset {original_preset_name} not found")

        self.original_preset_name = original_preset_name

        self.preset_name = TextInput(
            label="Preset Name",
            default=preset["name"],
            max_length=100
        )

        self.tier = TextInput(
            label="Ship Tier",
            default=preset["tier"],
            max_length=50
        )

        self.team_size = TextInput(
            label="Team Size",
            default=preset["team_size"],
            max_length=20
        )

        self.point_budget = TextInput(
            label="Point Budget",
            default=str(preset["point_budget"]),
            max_length=4
        )

        self.required_ships = TextInput(
            label="Required Ships",
            default=str(preset["required_ships"]),
            max_length=2
        )

        self.add_item(self.preset_name)
        self.add_item(self.tier)
        self.add_item(self.team_size)
        self.add_item(self.point_budget)
        self.add_item(self.required_ships)

    async def on_submit(self, interaction: Interaction):
        try:
            new_name = self.preset_name.value.strip()
            tier = self.tier.value.strip()
            team_size = self.team_size.value.strip()
            budget = int(self.point_budget.value.strip())
            required = int(self.required_ships.value.strip())

            if budget <= 0 or required <= 0:
                await interaction.response.send_message(
                    "❌ Budget and required ships must be positive numbers",
                    ephemeral=True
                )
                return

            # ✅ Check tier exists - NO GLOBALS
            ship_tiers_list = get_ship_tiers()
            tier_exists = any(t["name"].lower() == tier.lower() for t in ship_tiers_list)

            if not tier_exists:
                await interaction.response.send_message(
                    f"❌ Tier '{tier}' does not exist",
                    ephemeral=True
                )
                return

            # ✅ Load fresh presets - NO GLOBALS
            presets_list = get_presets()

            # Check name conflicts (only if name changed)
            name_changed = new_name.lower() != self.original_preset_name.lower()
            if name_changed:
                if any(p["name"].lower() == new_name.lower() for p in presets_list
                       if p["name"].lower() != self.original_preset_name.lower()):
                    await interaction.response.send_message(
                        f"❌ Preset name '{new_name}' already exists",
                        ephemeral=True
                    )
                    return

            # Update preset in list
            preset_found = False
            for preset in presets_list:
                if preset["name"].lower() == self.original_preset_name.lower():
                    preset["name"] = new_name
                    preset["tier"] = tier
                    preset["team_size"] = team_size
                    preset["point_budget"] = budget
                    preset["required_ships"] = required
                    preset_found = True
                    break

            if not preset_found:
                await interaction.response.send_message(
                    f"❌ Preset not found in file",
                    ephemeral=True
                )
                return

            # ✅ Save directly - NO GLOBALS
            save_presets(presets_list)

            await interaction.response.send_message(
                f"✅ **Preset '{new_name}' updated!**\n"
                f"🎯 Tier: {tier}\n"
                f"👥 Team Size: {team_size}\n"
                f"💰 Budget: {budget} points\n"
                f"🚢 Required Ships: {required}",
                ephemeral=False
            )

            bot_logger.info(f"Preset edited: {self.original_preset_name} → {new_name}")

        except ValueError:
            await interaction.response.send_message(
                "❌ Invalid number format",
                ephemeral=True
            )
        except Exception as e:
            bot_logger.error(f"Error in EditPresetModal: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ Error: {str(e)}",
                ephemeral=True
            )


class CreateShipTierModal(Modal, title="Create New Ship Tier"):
    """Modal to create a new ship tier"""

    def __init__(self):
        super().__init__()

        self.tier_name = TextInput(
            label="Tier Name",
            placeholder="e.g., Tier 8, High Tier",
            max_length=50
        )

        self.tier_code = TextInput(
            label="Tier Code (optional)",
            placeholder="e.g., T8, HT",
            max_length=10,
            required=False
        )

        self.add_item(self.tier_name)
        self.add_item(self.tier_code)

    async def on_submit(self, interaction: Interaction):
        try:
            name = self.tier_name.value.strip()
            code = self.tier_code.value.strip() if self.tier_code.value else name[:2].upper()

            # ✅ Load fresh - NO GLOBALS
            ship_tiers_list = get_ship_tiers()

            if any(t["name"].lower() == name.lower() for t in ship_tiers_list):
                await interaction.response.send_message(
                    f"❌ Tier **{name}** already exists",
                    ephemeral=True
                )
                return

            tier = {
                "name": name,
                "tier_code": code,
                "ships": {},
                "created_at": datetime.now().isoformat()
            }

            ship_tiers_list.append(tier)

            # ✅ Save directly - NO GLOBALS
            save_ship_tiers(ship_tiers_list)

            await interaction.response.send_message(
                f"✅ New ship tier **{name}** ({code}) created!\n"
                f"Use `/addship` to start adding ships to this tier.",
                ephemeral=False
            )

            bot_logger.info(f"Ship tier created: {name} ({code})")

        except Exception as e:
            bot_logger.error(f"Error in CreateShipTierModal: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


# ========================================
# DISCORD COMMANDS - ALL USE get_presets() / get_ship_tiers()
# ========================================

async def validatelineup(interaction: Interaction):
    """Validate a fleet lineup with IMPROVED UI/UX"""
    try:
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()

        if not tournaments_list:
            await interaction.response.send_message(
                "❌ No tournaments available. Create one first using `/createtournament`",
                ephemeral=True
            )
            return

        # Create improved view
        view = ImprovedValidateLineupView(tournaments_list)

        embed = discord.Embed(
            title="Lineup Validator",
            description=(
                "**Step 1:** Select a tournament from the dropdown below\n"
                "**Step 2:** Click **Enter Lineup** to submit your ships\n"
                "**Step 3:** Get validation results!\n\n"
            ),
            color=discord.Color.blue()
        )

        embed.set_footer(
            text="Use /quickvalidate for faster validation | /pickships for visual selector"
        )

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    except Exception as e:
        bot_logger.error(f"Error in validate_lineup: {e}", exc_info=True)
        await interaction.response.send_message(
            f"❌ An error occurred: {str(e)}",
            ephemeral=True
        )

async def quickvalidate(interaction: Interaction, tournament: str, ships: str):
    """Quick validate without selector"""
    await interaction.response.defer(ephemeral=False)
    await validate_lineup_internal(interaction, tournament, ships)


async def pickships(interaction: Interaction, tournament: str):
    """Interactive ship picker"""
    try:
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()

        tournament_obj = next(
            (t for t in tournaments_list if
             (t.get("short_name", "") or t.get("name", "")).lower() == tournament.lower()),
            None
        )

        if not tournament_obj:
            await interaction.response.send_message(f"❌ Tournament '{tournament}' not found", ephemeral=True)
            return

        preset_name = tournament_obj.get("fleet_preset")
        if not preset_name:
            await interaction.response.send_message(
                f"❌ Tournament does not have a fleet preset assigned",
                ephemeral=True
            )
            return

        # Load fresh data
        presets_list = get_presets()
        preset = next((p for p in presets_list if p["name"].lower() == preset_name.lower()), None)

        if not preset:
            await interaction.response.send_message(f"❌ Preset '{preset_name}' not found", ephemeral=True)
            return

        ship_tiers_list = get_ship_tiers()
        tier = next((t for t in ship_tiers_list if t["name"].lower() == preset["tier"].lower()), None)

        if not tier:
            await interaction.response.send_message(f"❌ Tier '{preset['tier']}' not found", ephemeral=True)
            return

        if not tier["ships"]:
            await interaction.response.send_message(
                f"❌ Tier '{preset['tier']}' has no ships. Add some using `/addship`",
                ephemeral=True
            )
            return

        view = ShipSelectorView(tournament_obj, preset, tier, interaction.user.id)

        tournament_name = tournament_obj.get("full_name") or tournament_obj.get("fullname") or tournament_obj.get(
            "name", "Unknown")

        embed = discord.Embed(
            title=f"Lineup Validator (Picker) - {tournament_name}",
            description=(
                f"**Preset:** {preset['name']}\n"
                f"**Budget:** {preset['point_budget']} points\n"
                f"**Required Ships:** {preset['required_ships']}\n"
                f"━━━━━━━━━━━━━━━━━━━━"
            ),
            color=discord.Color.blue()
        )

        embed.add_field(
            name="📋 How to Use",
            value=(
                "1️⃣ Select ships from the dropdown\n"
                "2️⃣ Use ◀/▶ buttons to navigate pages\n"
                "3️⃣ Use ➕/➖ to add/remove duplicates\n"
                "4️⃣ Click ✅ Validate when done"
            ),
            inline=False
        )

        embed.set_footer(text=f"{len(tier['ships'])} ships available | Budget tracking enabled")

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    except Exception as e:
        bot_logger.error(f"Error in pickships: {e}", exc_info=True)
        await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


async def viewtier(interaction: Interaction, tier: str):
    """View all ships in a tier"""
    try:
        ship_tiers_list = get_ship_tiers()
        tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

        if not tier_obj:
            await interaction.response.send_message(f"❌ Tier '{tier}' not found", ephemeral=True)
            return

        if not tier_obj["ships"]:
            await interaction.response.send_message(
                f"❌ Tier **{tier}** has no ships yet. Add some using `/addship`",
                ephemeral=True
            )
            return

        sorted_ships = sorted(tier_obj["ships"].items(), key=lambda x: get_ship_points(x[1]), reverse=True)

        embed = discord.Embed(
            title=f"🚢 {tier_obj['name']} Ships",
            description=f"Total: {len(sorted_ships)} ships",
            color=discord.Color.blue()
        )

        ships_per_field = 15
        for i in range(0, len(sorted_ships), ships_per_field):
            chunk = sorted_ships[i:i + ships_per_field]
            field_name = f"Ships ({i + 1}-{min(i + ships_per_field, len(sorted_ships))})" if len(
                sorted_ships) > ships_per_field else "Available Ships"

            ship_list = "\n".join([
                f"`{get_ship_points(ship_data):2d}pts` {ship} ({get_ship_class(ship_data)})"
                for ship, ship_data in chunk
            ])

            embed.add_field(name=field_name, value=ship_list, inline=True)

        embed.set_footer(text=f"Use /editship to modify ship values")

        await interaction.response.send_message(embed=embed, ephemeral=True)

    except Exception as e:
        bot_logger.error(f"Error in viewtier: {e}", exc_info=True)
        await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)


async def createpreset(interaction: Interaction):
    """Create a new fleet preset"""
    if interaction.user.guild_permissions.administrator:
        await interaction.response.send_modal(CreatePresetModal())
    else:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )


async def listpresets(interaction: Interaction):
    """List all available fleet presets"""
    presets_list = get_presets()

    if not presets_list:
        await interaction.response.send_message("❌ No presets available", ephemeral=True)
        return

    embed = discord.Embed(
        title="📋 Fleet Presets",
        description=f"Total: {len(presets_list)} presets",
        color=discord.Color.blue()
    )

    for preset in presets_list:
        # Check if preset is assigned to any tournament
        from data_manager import data_manager
        tournaments_list = await data_manager.get_tournaments()
        assigned_to = [
            t.get("full_name") or t.get("fullname") or t.get("name", "Unknown")
            for t in tournaments_list
            if t.get("fleet_preset") == preset["name"]
        ]

        embed.add_field(
            name=f"**{preset['name']}**",
            value=(
                f"Tier: {preset['tier']}\n"
                f"Size: {preset['team_size']}\n"
                f"Budget: {preset['point_budget']} points\n"
                f"Ships Required: {preset['required_ships']}\n"
                f"Assigned to: {', '.join(assigned_to) if assigned_to else 'None'}"
            ),
            inline=False
        )

    embed.set_footer(text=f"Use /assignpreset to link a preset to a tournament")
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def deletepreset(interaction: Interaction, name: str):
    """Delete a fleet preset"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # ✅ Load fresh - NO GLOBALS
    presets_list = get_presets()

    preset = next((p for p in presets_list if p["name"].lower() == name.lower()), None)

    if not preset:
        await interaction.response.send_message(
            f"❌ Preset '{name}' not found",
            ephemeral=True
        )
        return

    # Check if preset is assigned to any tournament
    from data_manager import data_manager
    tournaments_list = await data_manager.get_tournaments()
    assigned_tournaments = [
        t.get("full_name") or t.get("fullname") or t.get("name", "Unknown")
        for t in tournaments_list
        if t.get("fleet_preset") == name
    ]

    if assigned_tournaments:
        await interaction.response.send_message(
            f"❌ Cannot delete preset '{name}' - it's assigned to: {', '.join(assigned_tournaments)}\n"
            f"Unassign it first using `/assignpreset`",
            ephemeral=True
        )
        return

    # Remove preset
    presets_list = [p for p in presets_list if p["name"].lower() != name.lower()]

    # ✅ Save directly - NO GLOBALS
    save_presets(presets_list)

    await interaction.response.send_message(
        f"✅ Preset '{name}' deleted",
        ephemeral=False
    )

    bot_logger.info(f"Preset deleted: {name}")


async def editpreset(interaction: Interaction, name: str):
    """✅ FIXED: Edit an existing fleet preset - NO GLOBALS"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # ✅ Load fresh - NO GLOBALS
    presets_list = get_presets()

    preset = next((p for p in presets_list if p["name"].lower() == name.lower()), None)

    if not preset:
        await interaction.response.send_message(
            f"❌ Preset '{name}' not found",
            ephemeral=True
        )
        return

    # ✅ Only pass the preset name
    await interaction.response.send_modal(EditPresetModal(name))


async def assignpreset(interaction: Interaction, tournament: str, preset: str):
    """Assign a fleet preset to a tournament"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    from data_manager import data_manager

    # Get tournaments
    tournaments_list = await data_manager.get_tournaments()

    tournament_obj = next(
        (t for t in tournaments_list if
         (t.get("short_name", "") or t.get("name", "")).lower() == tournament.lower()),
        None
    )

    if not tournament_obj:
        await interaction.response.send_message(
            f"❌ Tournament '{tournament}' not found",
            ephemeral=True
        )
        return

    # ✅ Check if preset exists - NO GLOBALS
    presets_list = get_presets()
    preset_obj = next((p for p in presets_list if p["name"].lower() == preset.lower()), None)

    if not preset_obj:
        await interaction.response.send_message(
            f"❌ Preset '{preset}' not found",
            ephemeral=True
        )
        return

    # Assign preset to tournament
    tournament_obj["fleet_preset"] = preset_obj["name"]
    await data_manager.update_tournament(tournament_obj["short_name"], tournament_obj)

    await interaction.response.send_message(
        f"✅ Preset **{preset_obj['name']}** assigned to tournament **{tournament_obj.get('full_name') or tournament_obj.get('fullname') or tournament_obj.get('name', 'Unknown')}**\n"
        f"• Tier: {preset_obj['tier']}\n"
        f"• Budget: {preset_obj['point_budget']} points\n"
        f"• Required Ships: {preset_obj['required_ships']}",
        ephemeral=False
    )

    bot_logger.info(
        f"Preset assigned: {preset_obj['name']} to {tournament_obj.get('full_name') or tournament_obj.get('fullname') or tournament_obj.get('name', 'Unknown')}")


async def addshiptier(interaction: Interaction):
    """Create a new ship tier"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(CreateShipTierModal())


async def listtiers(interaction: Interaction):
    """List all ship tiers"""
    ship_tiers_list = get_ship_tiers()

    if not ship_tiers_list:
        await interaction.response.send_message("❌ No ship tiers available", ephemeral=True)
        return

    embed = discord.Embed(
        title="🚢 Ship Tiers",
        description=f"Total: {len(ship_tiers_list)} tiers",
        color=discord.Color.blue()
    )

    for tier in ship_tiers_list:
        ship_count = len(tier["ships"])
        total_value = sum([get_ship_points(ship_data) for ship_data in tier["ships"].values()])

        embed.add_field(
            name=f"**{tier['name']}** ({tier['tier_code']})",
            value=f"Ships: {ship_count} | Total Points: {total_value}\nUse `/viewtier {tier['name']}` to see all ships",
            inline=False
        )

    embed.set_footer(text=f"Use /viewtier <tier_name> to browse ships")
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def addship(interaction: Interaction, tier: str):
    """Add a single ship to a tier"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # Verify tier exists
    ship_tiers_list = get_ship_tiers()
    tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

    if not tier_obj:
        await interaction.response.send_message(
            f"❌ Tier '{tier}' not found",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(AddShipModal(tier))


async def bulkaddships(interaction: Interaction, tier: str):
    """Bulk add ships to a tier"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # Verify tier exists
    ship_tiers_list = get_ship_tiers()
    tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

    if not tier_obj:
        await interaction.response.send_message(
            f"❌ Tier '{tier}' not found",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(BulkShipImportModal(tier))


async def editship(interaction: Interaction, tier: str, ship: str):
    """Edit a ship's point value"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # Load fresh data
    ship_tiers_list = get_ship_tiers()
    tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

    if not tier_obj:
        await interaction.response.send_message(
            f"❌ Tier '{tier}' not found",
            ephemeral=True
        )
        return

    current_value = tier_obj["ships"].get(ship)

    if current_value is None:
        await interaction.response.send_message(
            f"❌ Ship '{ship}' not found in tier '{tier}'",
            ephemeral=True
        )
        return

    # Get points value
    points = current_value if isinstance(current_value, int) else current_value.get("points", 0)

    await interaction.response.send_modal(EditShipValueModal(tier, ship, points))


async def bulkeditclasses(interaction: Interaction, tier: str):
    """Bulk edit ship classes in a tier"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # Verify tier exists
    ship_tiers_list = get_ship_tiers()
    tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

    if not tier_obj:
        await interaction.response.send_message(
            f"❌ Tier '{tier}' not found",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(BulkEditShipClassModal(tier))


async def deleteship(interaction: Interaction, tier: str, ship: str):
    """Delete a ship from a tier"""
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command",
            ephemeral=True
        )
        return

    # Load fresh data
    ship_tiers_list = get_ship_tiers()
    tier_obj = next((t for t in ship_tiers_list if t["name"].lower() == tier.lower()), None)

    if not tier_obj:
        await interaction.response.send_message(
            f"❌ Tier '{tier}' not found",
            ephemeral=True
        )
        return

    if ship not in tier_obj["ships"]:
        await interaction.response.send_message(
            f"❌ Ship '{ship}' not found in tier '{tier}'",
            ephemeral=True
        )
        return

    del tier_obj["ships"][ship]

    # ✅ Save directly - NO GLOBALS
    save_ship_tiers(ship_tiers_list)

    await interaction.response.send_message(
        f"✅ {ship} deleted from {tier}",
        ephemeral=False
    )

    bot_logger.info(f"Ship deleted: {ship} from {tier}")


async def shipinfo(interaction: Interaction):
    """Show all available ship tiers with their ships"""
    ship_tiers_list = get_ship_tiers()

    if not ship_tiers_list:
        await interaction.response.send_message("❌ No ship tiers available", ephemeral=True)
        return

    embed = discord.Embed(
        title="📋 Available Ship Tiers",
        description=f"Total Tiers: {len(ship_tiers_list)}",
        color=discord.Color.blue()
    )

    for tier in ship_tiers_list:
        ship_count = len(tier["ships"])
        embed.add_field(
            name=f"{tier['name']} ({tier['tier_code']})",
            value=f"Ships: {ship_count}",
            inline=False
        )

    await interaction.response.send_message(embed=embed, ephemeral=True)


# ========================================
# INITIALIZE MODULE
# ========================================

def init_fleet_presets_module(bot_ref, tournaments_ref):
    """✅ Initialize fleet presets commands - NO GLOBAL LOADING"""
    global bot, _cached_tournaments

    bot = bot_ref
    _cached_tournaments = tournaments_ref

    bot_logger.info("✅ Fleet presets module initialized (NO GLOBAL VARIABLES FOR SAVE/LOAD)")

    # Register all commands
    @bot.tree.command(
        name="validatelineup",
        description="Validate a fleet lineup",
        guilds=GUILD_OBJS
    )
    async def validatelineup_cmd(interaction: Interaction):
        await validatelineup(interaction)

    @bot.tree.command(
        name="quickvalidate",
        description="Quick validate a lineup",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(
        tournament="Tournament name",
        ships="Ship list (comma or newline separated)"
    )
    @app_commands.autocomplete(tournament=tournament_autocomplete)
    async def quickvalidate_cmd(interaction: Interaction, tournament: str, ships: str):
        await quickvalidate(interaction, tournament, ships)

    @bot.tree.command(
        name="pickships",
        description="Ship picker for lineup validation",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tournament="Tournament name")
    @app_commands.autocomplete(tournament=tournament_autocomplete)
    async def pickships_cmd(interaction: Interaction, tournament: str):
        await pickships(interaction, tournament)

    @bot.tree.command(
        name="viewtier",
        description="View all ships in a tier",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    async def viewtier_cmd(interaction: Interaction, tier: str):
        await viewtier(interaction, tier)

    @bot.tree.command(
        name="createpreset",
        description="Create a new fleet preset",
        guilds=GUILD_OBJS
    )
    async def createpreset_cmd(interaction: Interaction):
        await createpreset(interaction)

    @bot.tree.command(
        name="listpresets",
        description="List all fleet presets",
        guilds=GUILD_OBJS
    )
    async def listpresets_cmd(interaction: Interaction):
        await listpresets(interaction)

    @bot.tree.command(
        name="deletepreset",
        description="Delete a fleet preset",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(name="Preset name to delete")
    @app_commands.autocomplete(name=preset_autocomplete)
    async def deletepreset_cmd(interaction: Interaction, name: str):
        await deletepreset(interaction, name)

    @bot.tree.command(
        name="editpreset",
        description="Edit an existing fleet preset",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(name="Preset name to edit")
    @app_commands.autocomplete(name=preset_autocomplete)
    async def editpreset_cmd(interaction: Interaction, name: str):
        await editpreset(interaction, name)

    @bot.tree.command(
        name="assignpreset",
        description="Assign a fleet preset to a tournament",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(
        tournament="Tournament name",
        preset="Preset name to assign"
    )
    @app_commands.autocomplete(tournament=tournament_autocomplete)
    @app_commands.autocomplete(preset=preset_autocomplete)
    async def assignpreset_cmd(interaction: Interaction, tournament: str, preset: str):
        await assignpreset(interaction, tournament, preset)

    @bot.tree.command(
        name="addshiptier",
        description="Create a new ship tier",
        guilds=GUILD_OBJS
    )
    async def addshiptier_cmd(interaction: Interaction):
        await addshiptier(interaction)

    @bot.tree.command(
        name="listtiers",
        description="List all ship tiers",
        guilds=GUILD_OBJS
    )
    async def listtiers_cmd(interaction: Interaction):
        await listtiers(interaction)

    @bot.tree.command(
        name="addship",
        description="Add a single ship to a tier",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    async def addship_cmd(interaction: Interaction, tier: str):
        await addship(interaction, tier)

    @bot.tree.command(
        name="bulkaddships",
        description="Bulk add multiple ships to a tier",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    async def bulkaddships_cmd(interaction: Interaction, tier: str):
        await bulkaddships(interaction, tier)

    @bot.tree.command(
        name="editship",
        description="Edit a ship's point value",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name", ship="Ship name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    @app_commands.autocomplete(ship=ship_autocomplete)
    async def editship_cmd(interaction: Interaction, tier: str, ship: str):
        await editship(interaction, tier, ship)

    @bot.tree.command(
        name="bulkeditclasses",
        description="Bulk edit ship classes in a tier",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    async def bulkeditclasses_cmd(interaction: Interaction, tier: str):
        await bulkeditclasses(interaction, tier)

    @bot.tree.command(
        name="deleteship",
        description="Delete a ship from a tier",
        guilds=GUILD_OBJS
    )
    @app_commands.describe(tier="Ship tier name", ship="Ship name")
    @app_commands.autocomplete(tier=tier_autocomplete)
    @app_commands.autocomplete(ship=ship_autocomplete)
    async def deleteship_cmd(interaction: Interaction, tier: str, ship: str):
        await deleteship(interaction, tier, ship)

    @bot.tree.command(
        name="shipinfo",
        description="Show all available ship tiers",
        guilds=GUILD_OBJS
    )
    async def shipinfo_cmd(interaction: Interaction):
        await shipinfo(interaction)

    print("✅ Fleet presets module loaded with ALL COMMANDS - ZERO GLOBAL VARIABLES IN SAVE/LOAD")