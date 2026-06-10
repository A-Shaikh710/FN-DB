# ========================================
# FILTERABLE SHIP VIEWER - DYNAMIC CLASSES
# ========================================

import discord
from discord import ui, Interaction
from discord.ui import View, Select, Button
from typing import List, Dict, Optional
from utils import bot_logger

class ShipFilterView(View):
    """Interactive view for filtering and viewing ships by class and points"""

    def __init__(self, tier_obj: dict, author_id: int):
        super().__init__(timeout=180)
        self.tier_obj = tier_obj
        self.author_id = author_id

        # Current filters
        self.selected_class = None
        self.selected_points_range = None
        self.page = 0
        self.ships_per_page = 10

        # Extract unique classes dynamically from ships
        self.ship_classes = self._extract_classes()
        self.point_ranges = [
            ("All Points", None),
            ("10-15 Points", (10, 15)),
            ("16-20 Points", (16, 20)),
            ("21+ Points", (21, 999)),
        ]

        self.update_filters()

    def _extract_classes(self) -> List[str]:
        """Extract ship classes dynamically from tier data"""
        classes = set()

        for ship_name, ship_data in self.tier_obj["ships"].items():
            # Support both old format (int) and new format (dict)
            if isinstance(ship_data, dict):
                ship_class = ship_data.get("class", "Other")
            else:
                ship_class = "Other"  # Legacy ships without class

            classes.add(ship_class)

        return sorted(list(classes))

    def _get_ship_class(self, ship_name: str) -> str:
        """Get ship class from data"""
        ship_data = self.tier_obj["ships"].get(ship_name)

        if isinstance(ship_data, dict):
            return ship_data.get("class", "Other")
        else:
            return "Other"  # Legacy format

    def _get_ship_points(self, ship_name: str) -> int:
        """Get ship points from data (supports both formats)"""
        ship_data = self.tier_obj["ships"].get(ship_name)

        if isinstance(ship_data, dict):
            return ship_data.get("points", 0)
        else:
            return ship_data  # Legacy format (int)

    def update_filters(self):
        """Update the dropdown options based on current filters"""
        self.clear_items()

        # Class selector
        class_options = [
            discord.SelectOption(label="All Classes", value="all", default=(self.selected_class is None))
        ]

        for cls in self.ship_classes:
            class_options.append(
                discord.SelectOption(
                    label=cls,
                    value=cls.lower(),
                    default=(self.selected_class == cls.lower())
                )
            )

        class_select = Select(
            placeholder="Filter by Class",
            min_values=1,
            max_values=1,
            options=class_options[:25]
        )
        class_select.callback = self.class_filter_callback
        self.add_item(class_select)

        # Points range selector
        points_options = [
            discord.SelectOption(
                label=label,
                value=str(point_range) if point_range else "all",
                default=(self.selected_points_range == point_range)
            )
            for label, point_range in self.point_ranges
        ]

        points_select = Select(
            placeholder="Filter by Points",
            min_values=1,
            max_values=1,
            options=points_options
        )
        points_select.callback = self.points_filter_callback
        self.add_item(points_select)

        # Pagination buttons
        self.add_item(Button(label="◀ Previous", style=discord.ButtonStyle.secondary, custom_id="prev_page"))
        self.add_item(Button(label="Next ▶", style=discord.ButtonStyle.secondary, custom_id="next_page"))
        self.add_item(Button(label="⏮ First", style=discord.ButtonStyle.primary, custom_id="first_page"))
        self.add_item(Button(label="Last ⏭", style=discord.ButtonStyle.primary, custom_id="last_page"))

        # Set button callbacks
        for item in self.children:
            if isinstance(item, Button):
                if item.custom_id == "prev_page":
                    item.callback = self.prev_page_callback
                elif item.custom_id == "next_page":
                    item.callback = self.next_page_callback
                elif item.custom_id == "first_page":
                    item.callback = self.first_page_callback
                elif item.custom_id == "last_page":
                    item.callback = self.last_page_callback

    async def class_filter_callback(self, interaction: Interaction):
        """Handle class filter change"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            # ✅ Safely get selected value
            try:
                selected_value = interaction.data["values"][0]
            except (KeyError, IndexError) as e:
                bot_logger.error(f"Error getting filter value: {e}")
                await interaction.response.send_message(
                    "❌ Selection error. Please try again.",
                    ephemeral=True
                )
                return

            self.selected_class = None if selected_value == "all" else selected_value
            self.page = 0
            self.update_filters()

            # ✅ Validate page before rendering
            filtered_ships = self.get_filtered_ships()
            max_page = max(0, (len(filtered_ships) - 1) // self.ships_per_page) if filtered_ships else 0
            self.page = min(self.page, max_page)

            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in class_filter_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ An unexpected error occurred. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    async def points_filter_callback(self, interaction: Interaction):
        """Handle points filter change"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            try:
                selected_value = interaction.data["values"][0]
            except (KeyError, IndexError) as e:
                bot_logger.error(f"Error getting points filter: {e}")
                await interaction.response.send_message(
                    "❌ Selection error. Please try again.",
                    ephemeral=True
                )
                return

            if selected_value == "all":
                self.selected_points_range = None
            else:
                import ast
                self.selected_points_range = ast.literal_eval(selected_value)

            self.page = 0
            self.update_filters()

            # Validate page
            filtered_ships = self.get_filtered_ships()
            max_page = max(0, (len(filtered_ships) - 1) // self.ships_per_page) if filtered_ships else 0
            self.page = min(self.page, max_page)

            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in points_filter_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ An unexpected error occurred. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    async def prev_page_callback(self, interaction: Interaction):
        """Go to previous page"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            if self.page > 0:
                self.page -= 1
            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in prev_page_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ Navigation error. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    async def next_page_callback(self, interaction: Interaction):
        """Go to next page"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            filtered_ships = self.get_filtered_ships()
            max_page = max(0, (len(filtered_ships) - 1) // self.ships_per_page) if filtered_ships else 0

            if self.page < max_page:
                self.page += 1

            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in next_page_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ Navigation error. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    async def first_page_callback(self, interaction: Interaction):
        """Go to first page"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            self.page = 0
            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in first_page_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ Navigation error. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    async def last_page_callback(self, interaction: Interaction):
        """Go to last page"""
        try:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("❌ You cannot interact with this view", ephemeral=True)
                return

            filtered_ships = self.get_filtered_ships()
            self.page = max(0, (len(filtered_ships) - 1) // self.ships_per_page)
            await interaction.response.edit_message(embed=self.get_embed(), view=self)

        except Exception as e:
            bot_logger.error(f"Error in last_page_callback: {e}", exc_info=True)
            try:
                await interaction.response.send_message(
                    "❌ Navigation error. Please try again.",
                    ephemeral=True
                )
            except:
                pass

    def get_filtered_ships(self) -> List[tuple]:
        """Get ships based on current filters"""
        ships = []

        for ship_name in self.tier_obj["ships"].keys():
            points = self._get_ship_points(ship_name)
            ship_class = self._get_ship_class(ship_name)

            # Apply class filter
            if self.selected_class:
                if ship_class.lower() != self.selected_class:
                    continue

            # Apply points filter
            if self.selected_points_range:
                min_pts, max_pts = self.selected_points_range
                if not (min_pts <= points <= max_pts):
                    continue

            ships.append((ship_name, points, ship_class))

        return sorted(ships, key=lambda x: x[1], reverse=True)

    def get_embed(self) -> discord.Embed:
        """Create embed for current page"""
        filtered_ships = self.get_filtered_ships()
        start_idx = self.page * self.ships_per_page
        end_idx = start_idx + self.ships_per_page
        page_ships = filtered_ships[start_idx:end_idx]
        max_page = max(0, (len(filtered_ships) - 1) // self.ships_per_page)

        embed = discord.Embed(
            title=f"🚢 {self.tier_obj['name']} - Ship Browser",
            color=discord.Color.blue()
        )

        filter_info = "Filters: "
        if self.selected_class:
            filter_info += f"Class: {self.selected_class.title()} | "
        if self.selected_points_range:
            min_pts, max_pts = self.selected_points_range
            filter_info += f"Points: {min_pts}-{max_pts} | "
        filter_info += f"Found: {len(filtered_ships)} ships"

        embed.description = filter_info

        if page_ships:
            ships_text = ""
            for ship_name, points, ship_class in page_ships:
                ships_text += f"`{points:2d}pts` **{ship_name}** - *{ship_class}*\n"

            embed.add_field(name="Ships", value=ships_text, inline=False)
        else:
            embed.add_field(name="Ships", value="No ships match the selected filters", inline=False)

        embed.set_footer(text=f"Page {self.page + 1}/{max_page + 1} | Total: {len(filtered_ships)} ships")

        return embed
