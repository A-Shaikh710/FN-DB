import os
import json
import asyncio
import discord
from discord import app_commands, Interaction
from discord.ext import commands
from discord.ui import View, Select, Button, Modal, TextInput
from data_manager import data_manager
from command_manager import check_dropdown_enabled, command_permissions
from datetime import datetime
from config import (
    MAPS_FILE,
    MAP_WEEKS_FILE,
    TOURNAMENTS_FILE,
    DOCUMENTS_FILE,
    GUILD_OBJS,
    BOT_MANAGER_ROLE,
    MAP_VOTES_FILE,
)
from utils import (
    load_json,
    save_json,
    bot_logger,
)

# Additional constants used by original maps.py
TOURNAMENT_MAPS_FILE = "data/tournamentmaps.json"
GRAPHICS_DIR = os.path.join("resources", "graphics")

# ============================================================
# CORE HELPERS
# ============================================================

async def load_maps() -> list:
    """Load all maps - NOW USES DATAMANAGER"""
    return await data_manager.get_maps()

async def save_maps(maps: list) -> None:
    """Save maps - handled by DataManager"""
    await data_manager.save_maps(maps)

async def load_map_weeks() -> list:
    """Load map weeks - NOW USES DATAMANAGER"""
    return await data_manager.get_map_weeks()

async def save_map_weeks(data: list) -> None:
    """Save map weeks - NOW USES DATAMANAGER"""
    await data_manager.save_map_weeks(data)

async def load_tournaments() -> list:
    """Load tournaments - NOW USES DATAMANAGER"""
    return await data_manager.get_tournaments()

async def load_tournament_maps() -> list:
    """Load tournament maps - NOW USES DATAMANAGER"""
    return await data_manager.get_tournament_maps()

async def save_tournament_maps(data: list) -> None:
    """Save tournament maps - NOW USES DATAMANAGER"""
    await data_manager.save_tournament_maps(data)

def is_admin_or_manager(interaction: discord.Interaction) -> bool:
    """Check if user is admin or has Bot Manager role."""
    if interaction.user.guild_permissions.administrator:
        return True
    if any(r.name == BOT_MANAGER_ROLE for r in interaction.user.roles):
        return True
    return False

def is_admin_or_manager_decorator():
    async def predicate(interaction: discord.Interaction) -> bool:
        return is_admin_or_manager(interaction)

    return app_commands.check(predicate)

# ============================================================
# VOTE STORAGE
# ============================================================

async def load_votes() -> dict:
    return await data_manager.get_votes()

async def save_votes(votes: dict) -> None:
    await data_manager.save_votes(votes)

# ============================================================
# CORE MAP CRUD VIA /map (DROPDOWN)
# ============================================================

class UploadMapModal(Modal, title="Upload Map"):
    """Modal for uploading a new map."""

    def __init__(self) -> None:
        super().__init__()
        self.map_name = TextInput(label="Map Name", max_length=100)
        self.map_size = TextInput(
            label="Map Size",
            placeholder="42x42km / 48x48km / etc.",
            max_length=50,
        )
        self.map_url = TextInput(
            label="Map Image URL",
            placeholder="https://example.com/map.png",
            max_length=300,
        )
        self.add_item(self.map_name)
        self.add_item(self.map_size)
        self.add_item(self.map_url)

    async def on_submit(self, interaction: Interaction) -> None:
        try:
            # Get current map count for ID
            current_maps = await data_manager.get_maps()

            new_map = {
                "id": len(current_maps) + 1,
                "name": self.map_name.value.strip(),
                "size": self.map_size.value.strip(),
                "image_url": self.map_url.value.strip(),
                "added_by": interaction.user.id,
            }

            # Use DataManager's add_map method
            success = await data_manager.add_map(new_map)

            if not success:
                await interaction.response.send_message(
                    f"❌ A map named **{new_map['name']}** already exists!",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title="✅ Map Uploaded",
                description=f"Name: {new_map['name']}\nSize: {new_map['size']}",
                color=discord.Color.green(),
            )
            if new_map["image_url"]:
                embed.set_image(url=new_map["image_url"])
            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error in UploadMapModal: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )


class EditMapModal(Modal, title="Edit Map"):
    """Modal for editing an existing map."""

    def __init__(self, map_data: dict) -> None:
        super().__init__()
        self.map_data = map_data
        self.name = TextInput(
            label="Map Name",
            default=map_data.get("name", ""),
            max_length=100,
        )
        self.size = TextInput(
            label="Map Size",
            default=map_data.get("size", ""),
            max_length=50,
            required=False,
        )
        self.image_url = TextInput(
            label="Map Image URL",
            default=map_data.get("image_url", ""),
            required=False,
            max_length=300,
        )
        self.add_item(self.name)
        self.add_item(self.size)
        self.add_item(self.image_url)

    async def on_submit(self, interaction: Interaction) -> None:
        try:
            old_name = self.mapdata.get('name', '')

            updated_data = {
                'name': self.name.value.strip(),
                'size': self.size.value.strip(),
                'imageurl': self.imageurl.value.strip()
            }

            # Use DataManager's new update_map method
            success = await datamanager.update_map(old_name, updated_data)

            if success:
                await interaction.response.send_message(
                    f"✅ Map **{updated_data['name']}** updated successfully!",
                    ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    "❌ Map not found.",
                    ephemeral=True
                )

        except Exception as e:
            bot_logger.error(f"Error in EditMapModal: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )


class ConfirmDeleteView(View):
    """Confirmation dialog for deleting a map."""

    def __init__(self, map_obj: dict) -> None:
        super().__init__(timeout=60)
        self.map_obj = map_obj

    @discord.ui.button(label="Confirm Delete", style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: Interaction, button: Button) -> None:
        try:
            # Use DataManager's delete_map method
            success = await data_manager.delete_map(self.map_obj.get("name", ""))

            if success:
                await interaction.response.edit_message(
                    content=f"✅ Map **{self.map_obj.get('name', 'Unnamed Map')}** deleted.",
                    view=None,
                )
            else:
                await interaction.response.edit_message(
                    content=f"❌ Failed to delete map **{self.map_obj.get('name', 'Unnamed Map')}**.",
                    view=None,
                )

        except Exception as e:
            bot_logger.error(f"Error deleting map: {e}", exc_info=True)
            await interaction.response.edit_message(
                content=f"❌ An error occurred: {str(e)}",
                view=None,
            )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: Interaction, button: Button) -> None:
        await interaction.response.edit_message(
            content="❌ Deletion cancelled.",
            view=None,
        )


class MapSelectDropdown(Select):
    """Dropdown to select a map for edit/delete."""

    def __init__(self, maps: list, action: str, page: int = 0) -> None:
        self.maps = maps
        self.action = action
        self.page = page

        # Pagination: max 25 items per page
        start_idx = page * 25
        end_idx = min(start_idx + 25, len(maps))
        page_maps = maps[start_idx:end_idx]

        options = [
            discord.SelectOption(
                label=m.get("name", "Unnamed Map")[:100],  # Truncate to 100 chars
                description=f"Size: {m.get('size', 'Unknown')}"[:100],
                value=str(start_idx + i),
            )
            for i, m in enumerate(page_maps)
        ]

        super().__init__(
            placeholder=f"Select a map to {action}... (Page {page + 1}/{(len(maps) - 1) // 25 + 1})",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        idx = int(self.values[0])
        map_obj = self.maps[idx]

        if self.action == "edit":
            await interaction.response.send_modal(EditMapModal(map_obj))
        elif self.action == "delete":
            view = ConfirmDeleteView(map_obj)
            await interaction.response.send_message(
                f"Are you sure you want to delete **{map_obj.get('name', 'Unnamed Map')}**?",
                view=view,
                ephemeral=True,
            )


class MapSelectView(View):
    """View containing MapSelectDropdown with pagination."""

    def __init__(self, maps: list, action: str, page: int = 0) -> None:
        super().__init__(timeout=60)
        self.maps = maps
        self.action = action
        self.page = page

        # Add dropdown
        self.add_item(MapSelectDropdown(maps, action, page))

        # Add pagination buttons if needed
        total_pages = (len(maps) - 1) // 25 + 1
        if total_pages > 1:
            if page > 0:
                self.add_item(PrevPageButton(page))
            if page < total_pages - 1:
                self.add_item(NextPageButton(page))


class PrevPageButton(Button):
    """Previous page button for map selection."""

    def __init__(self, current_page: int) -> None:
        super().__init__(label="◀ Previous Page", style=discord.ButtonStyle.secondary, row=1)
        self.current_page = current_page

    async def callback(self, interaction: Interaction) -> None:
        view: MapSelectView = self.view  # type: ignore
        new_page = self.current_page - 1
        new_view = MapSelectView(view.maps, view.action, new_page)
        await interaction.response.edit_message(view=new_view)


class NextPageButton(Button):
    """Next page button for map selection."""

    def __init__(self, current_page: int) -> None:
        super().__init__(label="Next Page ▶", style=discord.ButtonStyle.secondary, row=1)
        self.current_page = current_page

    async def callback(self, interaction: Interaction) -> None:
        view: MapSelectView = self.view  # type: ignore
        new_page = self.current_page + 1
        new_view = MapSelectView(view.maps, view.action, new_page)
        await interaction.response.edit_message(view=new_view)


class BulkMapImportModal(Modal, title="Bulk Import Maps"):
    """Bulk import maps via textarea input."""

    def __init__(self) -> None:
        super().__init__()
        self.maps_input = TextInput(
            label="Maps (one per line)",
            placeholder="Format: Name | Size | ImageURL\nExample: Ocean | 42x42km | https://...",
            style=discord.TextStyle.paragraph,
            max_length=4000,
        )
        self.add_item(self.maps_input)

    async def on_submit(self, interaction: Interaction) -> None:
        try:
            successful = 0
            duplicates = []
            failed = []

            lines = [line.strip() for line in self.maps_input.value.split("\n") if line.strip()]

            # Get current map count for ID generation
            current_maps = await data_manager.get_maps()
            next_id = len(current_maps) + 1

            for line in lines:
                try:
                    parts = [p.strip() for p in line.split("|")]
                    if len(parts) < 2:
                        failed.append(f"{line} (missing name/size)")
                        continue

                    name, size = parts[0], parts[1]
                    image_url = parts[2] if len(parts) > 2 else ""

                    new_map = {
                        "id": next_id,
                        "name": name,
                        "size": size,
                        "image_url": image_url,
                        "added_by": interaction.user.id,
                    }

                    # Use DataManager's add_map method
                    success = await data_manager.add_map(new_map)

                    if success:
                        successful += 1
                        next_id += 1
                    else:
                        duplicates.append(name)

                except Exception as e:
                    failed.append(f"{line} (error: {e})")

            # Build response embed
            embed = discord.Embed(
                title="📥 Bulk Import Results",
                color=discord.Color.blue(),
            )
            embed.add_field(name="✅ Added", value=f"{successful} maps", inline=False)

            if duplicates:
                dup_text = ", ".join(duplicates[:5])
                if len(duplicates) > 5:
                    dup_text += f", ... and {len(duplicates) - 5} more"
                embed.add_field(name="⚠️ Duplicates Skipped", value=dup_text, inline=False)

            if failed:
                fail_text = "\n".join(failed[:5])
                if len(failed) > 5:
                    fail_text += f"\n... and {len(failed) - 5} more"
                embed.add_field(name="❌ Failed", value=fail_text, inline=False)

            # Get final count
            final_maps = await data_manager.get_maps()
            embed.set_footer(text=f"Total maps now: {len(final_maps)}")
            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error in BulkMapImportModal: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ An error occurred during bulk import:\n```{str(e)}```",
                ephemeral=True
            )


# ============================================================
# VIEW MAP INTERFACE (BROWSE, FILTER, SEARCH)
# ============================================================

class ViewMapView(View):
    """Interactive map viewer with multi-criteria filtering and navigation."""

    def __init__(self, maps: list, author_id: int, current_index: int = 0) -> None:
        super().__init__(timeout=120)
        self.all_maps = sorted(
            maps,
            key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower()),
        )
        self.author_id = author_id
        self.current_index = current_index

        # Filter state
        self.selected_sizes = []  # Multiple sizes
        self.name_filter = ""  # Name search term

        # Pagination state
        self.maps_per_page = 20  # Show 20 maps per page
        self.current_page = 0

        # Apply initial filters
        self.filtered_maps = self.apply_filters()

        # Calculate which page the current_index is on
        self.current_page = self.current_index // self.maps_per_page

        self.update_buttons()

    def apply_filters(self) -> list:
        """Apply all active filters to maps."""
        result = self.all_maps.copy()

        # Filter by sizes (if any selected)
        if self.selected_sizes:
            result = [m for m in result if m.get("size") in self.selected_sizes]

        # Filter by name (if search term provided)
        if self.name_filter:
            search_lower = self.name_filter.lower()
            result = [
                m for m in result
                if search_lower in m.get("name", "").lower()
            ]

        return result

    def get_active_filters_text(self) -> str:
        """Get text description of active filters."""
        filters = []
        if self.selected_sizes:
            filters.append(f"Size: {', '.join(self.selected_sizes)}")
        if self.name_filter:
            filters.append(f"Name: '{self.name_filter}'")

        if filters:
            return "**Active Filters:** " + " | ".join(filters)
        return "**No filters active** (showing all maps)"

    def get_total_pages(self) -> int:
        """Calculate total number of pages."""
        if not self.filtered_maps:
            return 1
        return (len(self.filtered_maps) - 1) // self.maps_per_page + 1

    def get_page_maps(self) -> list:
        """Get maps for current page."""
        start_idx = self.current_page * self.maps_per_page
        end_idx = start_idx + self.maps_per_page
        return self.filtered_maps[start_idx:end_idx]

    def update_buttons(self) -> None:
        self.clear_items()

        # Row 0: Size multi-select (takes full row)
        self.add_item(SizeMultiSelect(self))

        # Row 1: Filter and utility buttons
        # self.add_item(NameFilterButton(self.author_id))  # Uncomment if modal is fixed
        if self.selected_sizes or self.name_filter:
            self.add_item(ClearFiltersButton(self.author_id))

        # Row 2: Map navigation buttons (navigate through individual maps)
        if self.current_index > 0:
            self.add_item(PrevMapButton(self.author_id))
        if self.current_index < len(self.filtered_maps) - 1:
            self.add_item(NextMapButton(self.author_id))
        self.add_item(SearchMapViewButton(self.author_id))

        # Row 3: Page navigation buttons (navigate through pages of the list)
        total_pages = self.get_total_pages()
        if total_pages > 1:
            if self.current_page > 0:
                self.add_item(PrevPageMapButton(self.author_id))
            if self.current_page < total_pages - 1:
                self.add_item(NextPageMapButton(self.author_id))

    def get_embed(self) -> discord.Embed:
        if not self.filtered_maps:
            embed = discord.Embed(
                title="Map Pool",
                description="No maps match your filters.\n\n" + self.get_active_filters_text(),
                color=discord.Color.orange()
            )
            return embed

        m = self.filtered_maps[self.current_index]

        # Build description with paginated map list
        desc_lines = [self.get_active_filters_text(), "\n"]

        # Get maps for current page
        page_maps = self.get_page_maps()
        start_idx = self.current_page * self.maps_per_page

        # Add page indicator
        total_pages = self.get_total_pages()
        desc_lines.append(f"**📄 Page {self.current_page + 1} of {total_pages}**\n")

        # Add maps on this page
        for i, mp in enumerate(page_maps):
            actual_idx = start_idx + i
            marker = "**►**" if actual_idx == self.current_index else "  "
            desc_lines.append(
                f"{actual_idx + 1}. {marker} **{mp.get('name', 'Unknown')}** ({mp.get('size', 'Unknown')})"
            )

        embed = discord.Embed(
            title="🗺️ Map Pool",
            description="\n".join(desc_lines),
            color=discord.Color.blue(),
        )

        if m.get("image_url"):
            embed.set_image(url=m["image_url"])

        embed.set_footer(
            text=f"Viewing map {self.current_index + 1} of {len(self.filtered_maps)} • "
                 f"Page {self.current_page + 1}/{total_pages} • {len(page_maps)} maps on this page"
        )

        return embed

    @staticmethod
    def ordinal(n: int) -> str:
        if 10 <= n % 100 <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suffix}"


class NameFilterModal(Modal, title="Filter by Name"):
    """Modal for filtering maps by name."""

    def __init__(self, map_view: ViewMapView) -> None:
        super().__init__()
        self.map_view = map_view

        self.name_input = TextInput(
            label="Map name (partial match)",
            placeholder="Enter part of map name (leave empty to clear)",
            default=map_view.name_filter if map_view.name_filter else None,  # Fix: use None if empty
            required=False,
            max_length=50,
            style=discord.TextStyle.short  # Add style parameter
        )
        self.add_item(self.name_input)

    async def on_submit(self, interaction: Interaction) -> None:
        try:
            # Update filter
            self.map_view.name_filter = self.name_input.value.strip()

            # Apply filters and reset index
            self.map_view.filtered_maps = self.map_view.apply_filters()
            self.map_view.current_index = 0

            # Update UI
            self.map_view.update_buttons()

            await interaction.response.edit_message(
                embed=self.map_view.get_embed(),
                view=self.map_view,
            )
        except Exception as e:
            bot_logger.error(f"Error in NameFilterModal: {e}", exc_info=True)
            await interaction.response.send_message(
                f"❌ Error applying filter: {str(e)}",
                ephemeral=True
            )


class NameFilterButton(Button):
    """Button to open name filter modal."""

    def __init__(self, author_id: int) -> None:
        super().__init__(
            label="🔎 Name Filter",
            style=discord.ButtonStyle.secondary,
            row=1  # Row 1
        )
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore
        await interaction.response.send_modal(NameFilterModal(view))


class PrevPageMapButton(Button):
    """Previous page button for map list."""

    def __init__(self, author_id: int) -> None:
        super().__init__(
            label="◀ Prev Page",
            style=discord.ButtonStyle.primary,
            row=3
        )
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore

        if view.current_page > 0:
            view.current_page -= 1
            view.update_buttons()
            await interaction.response.edit_message(
                embed=view.get_embed(),
                view=view,
            )


class NextPageMapButton(Button):
    """Next page button for map list."""

    def __init__(self, author_id: int) -> None:
        super().__init__(
            label="Next Page ▶",
            style=discord.ButtonStyle.primary,
            row=3
        )
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore

        total_pages = view.get_total_pages()
        if view.current_page < total_pages - 1:
            view.current_page += 1
            view.update_buttons()
            await interaction.response.edit_message(
                embed=view.get_embed(),
                view=view,
            )


class ClearFiltersButton(Button):
    """Button to clear all filters."""

    def __init__(self, author_id: int) -> None:
        super().__init__(
            label="🔄 Clear Filters",
            style=discord.ButtonStyle.danger,
            row=1  # Row 1
        )
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore

        # Clear all filters
        view.selected_sizes = []
        view.name_filter = ""
        view.filtered_maps = view.apply_filters()
        view.current_index = 0

        # Update UI
        view.update_buttons()
        await interaction.response.edit_message(embed=view.get_embed(), view=view)


class PrevMapButton(Button):
    """Previous map button."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="◀ Prev Map", style=discord.ButtonStyle.secondary, row=2)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore
        if view.current_index > 0:
            view.current_index -= 1
            # Auto-switch page if needed
            view.current_page = view.current_index // view.maps_per_page
        view.update_buttons()
        await interaction.response.edit_message(
            embed=view.get_embed(),
            view=view,
        )


class NextMapButton(Button):
    """Next map button."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="Next Map ▶", style=discord.ButtonStyle.secondary, row=2)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore
        if view.current_index < len(view.filtered_maps) - 1:
            view.current_index += 1
            # Auto-switch page if needed
            view.current_page = view.current_index // view.maps_per_page
        view.update_buttons()
        await interaction.response.edit_message(
            embed=view.get_embed(),
            view=view,
        )


class SearchMapViewButton(Button):
    """Search button in map viewer."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="🔍 Search", style=discord.ButtonStyle.primary, row=2)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return

        view: ViewMapView = self.view  # type: ignore
        await interaction.response.send_modal(MapSearchModal(view))


class MapSearchModal(Modal, title="Search Map"):
    """Modal for searching maps by number or name."""

    def __init__(self, map_view: ViewMapView) -> None:
        super().__init__()
        self.map_view = map_view
        self.query = TextInput(
            label="Map number or name",
            placeholder="Enter number (e.g., 3) or name (e.g., Ocean)",
            required=True,
        )
        self.add_item(self.query)

    async def on_submit(self, interaction: Interaction) -> None:
        val = self.query.value.strip()
        if val.isdigit():
            idx = int(val) - 1
            if 0 <= idx < len(self.map_view.filtered_maps):
                self.map_view.current_index = idx
            else:
                await interaction.response.send_message(
                    "Invalid map number.",
                    ephemeral=True,
                )
                return
        else:
            match_idx = next(
                (
                    i
                    for i, m in enumerate(self.map_view.filtered_maps)
                    if val.lower() in m.get("name", "").lower()
                ),
                None,
            )
            if match_idx is None:
                await interaction.response.send_message(
                    f"No map found matching {val}.",
                    ephemeral=True,
                )
                return
            self.map_view.current_index = match_idx

        self.map_view.update_buttons()
        await interaction.response.edit_message(
            embed=self.map_view.get_embed(),
            view=self.map_view,
        )


# ============================================================
# /map ACTION DROPDOWN
# ============================================================

class MapActionSelect(Select):
    """Primary dropdown to choose map action."""

    def __init__(self, maps: list, interaction: discord.Interaction) -> None:
        self.maps = maps

        guild_id = interaction.guild.id if interaction.guild else None
        is_admin = is_admin_or_manager(interaction)

        # Define all possible options
        all_options = [
            ("add", "Add Map", "➕", "Create a new map"),
            ("edit", "Edit Map", "✏️", "Edit an existing map"),
            ("delete", "Delete Map", "🗑️", "Remove a map"),
            ("view", "View Maps", "👁️", "Browse maps visually"),
            ("bulk", "Bulk Import", "📥", "Import multiple maps at once"),
        ]

        options = []
        for value, label, emoji, description in all_options:
            full_key = f"map.{value}"

            # Check if this action is enabled in command manager
            is_enabled = command_permissions.is_command_enabled(full_key, guild_id)

            # Show option if:
            # - It's enabled, OR
            # - User is admin (admins see everything, including disabled options)
            if is_enabled or is_admin:
                # Add indicator for admins if option is disabled
                if not is_enabled and is_admin:
                    label = f"🔒 {label}"
                    description = f"{description} (DISABLED - Admin only)"

                options.append(
                    discord.SelectOption(
                        label=label,
                        value=value,
                        emoji=emoji,
                        description=description,
                    )
                )

        # If no options available (shouldn't happen, but safety check)
        if not options:
            options.append(
                discord.SelectOption(
                    label="No actions available",
                    value="none",
                    description="All actions are disabled"
                )
            )

        super().__init__(
            placeholder="Choose a map action...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: Interaction) -> None:
        action = self.values[0]

        try:
            if action == "none":
                await interaction.response.send_message("❌ No actions available.", ephemeral=True)
                return

            # Still check permissions (for safety and to show the reason)
            if not await check_dropdown_enabled(interaction, "map", action):
                return

            if action == "add":
                await interaction.response.send_modal(UploadMapModal())
                return

            maps = await load_maps()

            if action == "edit":
                if not maps:
                    await interaction.response.send_message(
                        "No maps to edit.",
                        ephemeral=True,
                    )
                    return
                view = MapSelectView(maps, "edit")
                await interaction.response.send_message(
                    "Select a map to edit:",
                    view=view,
                    ephemeral=True,
                )

            elif action == "delete":
                if not maps:
                    await interaction.response.send_message(
                        "No maps to delete.",
                        ephemeral=True,
                    )
                    return
                view = MapSelectView(maps, "delete")
                await interaction.response.send_message(
                    "Select a map to delete:",
                    view=view,
                    ephemeral=True,
                )

            elif action == "view":
                # Respond immediately to prevent timeout
                await interaction.response.defer(ephemeral=False)

                if not maps:
                    await interaction.followup.send(
                        "No maps available.",
                        ephemeral=True,
                    )
                    return

                # Create view
                view = ViewMapView(maps, interaction.user.id)
                embed = view.get_embed()

                # Send the followup message
                await interaction.followup.send(
                    embed=embed,
                    view=view,
                    ephemeral=True
                )

            elif action == "bulk":
                await interaction.response.send_modal(BulkMapImportModal())

        except Exception as e:
            bot_logger.error(f"Error in MapActionSelect callback for action '{action}': {e}", exc_info=True)

            # Try to respond if we haven't already
            if not interaction.response.is_done():
                try:
                    await interaction.response.send_message(
                        f"❌ An error occurred: {str(e)}",
                        ephemeral=True
                    )
                except:
                    pass
            else:
                try:
                    await interaction.followup.send(
                        f"❌ An error occurred: {str(e)}",
                        ephemeral=True
                    )
                except:
                    pass


class MapActionView(View):
    """View wrapping MapActionSelect."""
    def __init__(self, maps: list, interaction: discord.Interaction) -> None:
        super().__init__(timeout=60)
        self.add_item(MapActionSelect(maps, interaction))

# ============================================================
# UNIVERSAL QUICK SEARCH - /searchmap
# ============================================================

class SearchResultView(View):
    """Paginated view for search results."""

    def __init__(self, matches: list, query: str, author_id: int, current_index: int = 0) -> None:
        super().__init__(timeout=120)
        self.matches = matches
        self.query = query
        self.author_id = author_id
        self.current_index = current_index
        self.update_buttons()

    def update_buttons(self) -> None:
        self.clear_items()
        if self.current_index > 0:
            self.add_item(PrevSearchButton(self.author_id))
        if self.current_index < len(self.matches) - 1:
            self.add_item(NextSearchButton(self.author_id))
        self.add_item(SearchListButton(self.author_id))

    def get_embed(self) -> discord.Embed:
        m = self.matches[self.current_index]
        embed = discord.Embed(
            title=f"🔍 Search: {self.query}",
            description=f"**{m.get('name', 'Unnamed Map')}**\nSize: `{m.get('size', 'Unknown Size')}`",
            color=discord.Color.blue(),
        )
        if m.get("image_url"):
            embed.set_image(url=m["image_url"])

        embed.set_footer(
            text=f"Result {self.current_index + 1} of {len(self.matches)} | Use /map for full management"
        )
        return embed


class PrevSearchButton(Button):
    """Previous button for search results."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="◀ Prev", style=discord.ButtonStyle.secondary)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        view: SearchResultView = self.view  # type: ignore
        if view.current_index > 0:
            view.current_index -= 1
            view.update_buttons()
            await interaction.response.edit_message(
                embed=view.get_embed(),
                view=view,
            )


class NextSearchButton(Button):
    """Next button for search results."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="Next ▶", style=discord.ButtonStyle.secondary)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        view: SearchResultView = self.view  # type: ignore
        if view.current_index < len(view.matches) - 1:
            view.current_index += 1
            view.update_buttons()
            await interaction.response.edit_message(
                embed=view.get_embed(),
                view=view,
            )


class SearchListButton(Button):
    """Button to show full list of search results."""

    def __init__(self, author_id: int) -> None:
        super().__init__(label="📋 Show List", style=discord.ButtonStyle.primary)
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        view: SearchResultView = self.view  # type: ignore

        # Create list embed
        embed = discord.Embed(
            title=f"🔍 Search Results: {view.query}",
            description=f"Found **{len(view.matches)}** map(s)\n\n",
            color=discord.Color.blue(),
        )

        map_list = []
        for i, m in enumerate(view.matches, 1):
            marker = "👉" if i - 1 == view.current_index else "   "
            map_list.append(f"{marker} **{i}.** {m.get('name', 'Unnamed Map')} - `{m.get('size', 'Unknown')}`")

        embed.description += "\n".join(map_list[:25])  # Show max 25

        if len(view.matches) > 25:
            embed.add_field(
                name="⚠️ More Results",
                value=f"Showing 25 of {len(view.matches)} results.",
                inline=False,
            )

        embed.set_footer(text="Use ◀ Prev / Next ▶ buttons to navigate")

        await interaction.response.send_message(embed=embed, ephemeral=True)

async def handle_search_map(interaction: discord.Interaction, query: str) -> None:
    """Quick map search with visual results and pagination."""
    maps = await load_maps()
    if not maps:
        await interaction.response.send_message("No maps available.", ephemeral=True)
        return

    query_lower = query.lower().strip()
    matches = [
        m
        for m in maps
        if query_lower in m.get("name", "").lower()
        or query_lower in m.get("size", "").lower()
    ]

    if not matches:
        await interaction.response.send_message(
            f"No maps found matching **{query}**.",
            ephemeral=True,
        )
        return

    # Single result: simple embed
    if len(matches) == 1:
        m = matches[0]
        embed = discord.Embed(
            title=f"🗺️ {m.get('name', 'Unnamed Map')}",
            description=f"**Size:** {m.get('size', 'Unknown Size')}",
            color=discord.Color.green(),
        )
        if m.get("image_url"):
            embed.set_image(url=m["image_url"])
        embed.set_footer(text="Use /map for more options (edit, delete, etc.)")
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    # Multiple results: paginated view
    view = SearchResultView(matches, query, interaction.user.id)
    embed = view.get_embed()
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


# ============================================================
# MAP POOL MANAGEMENT (/mappool)
# (Taken from your original maps.py, logic preserved)
# ============================================================

class MapPoolActionView(View):
    def __init__(self, interaction: discord.Interaction) -> None:
        super().__init__(timeout=60)
        self.add_item(MapPoolActionSelect(interaction))


class MapPoolActionSelect(Select):
    def __init__(self, interaction: discord.Interaction) -> None:
        options = [
            discord.SelectOption(label="View Pool", value="view", description="View map pool"),
        ]
        if is_admin_or_manager(interaction):
            options.append(
                discord.SelectOption(label="Add Map", value="add", description="Add maps to pool")
            )
            options.append(
                discord.SelectOption(
                    label="Delete Map",
                    value="delete",
                    description="Remove maps from pool",
                )
            )
        super().__init__(
            placeholder="Choose an action",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: Interaction) -> None:
        action = self.values[0]
        tournaments = await load_tournaments()
        if not tournaments:
            await interaction.response.send_message("No tournaments found.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Select a tournament",
            view=TournamentSelectView(action, tournaments),  # Pass tournaments here
            ephemeral=True,
        )

class TournamentSelectView(View):
    def __init__(self, action: str, tournaments: list) -> None:
        super().__init__(timeout=60)
        self.add_item(TournamentSelect(action, tournaments))

class TournamentSelect(Select):
    def __init__(self, action: str, tournaments: list) -> None:  # Add tournaments parameter
        self.action = action
        # REMOVE this line: tournaments = load_tournaments()
        options = [
            discord.SelectOption(
                label=t["short_name"],
                description=t.get("full_name", "No name"),
                value=t["short_name"],
            )
            for t in tournaments
        ]
        super().__init__(
            placeholder="Select Tournament",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: Interaction):
        # DEFER IMMEDIATELY to prevent timeout
        await interaction.response.defer(ephemeral=True)

        shortname = self.values[0]

        try:
            pools = await load_tournament_maps()
            map_weeks = await load_map_weeks()

            if self.action == "view":
                pool = next((p for p in pools if p.get("tournament") == shortname), None)
                maps_in_pool = pool.get("maps", []) if pool else []

                if not maps_in_pool:
                    await interaction.followup.send(
                        f"No maps in pool for {shortname}.",
                        ephemeral=True
                    )
                    return

                all_maps = await load_maps()
                maps_lookup = {m["name"]: m for m in all_maps}
                tournament_weeks = next((t for t in map_weeks if t.get("tournament") == shortname), None)

                view = MapPoolListView(
                    shortname,
                    maps_in_pool,
                    maps_lookup,
                    tournament_weeks,
                    author_id=interaction.user.id
                )

                # Use followup.send after defer
                await interaction.followup.send(
                    content=view.get_list_text(),
                    embed=view.get_embed(),
                    view=view,
                    ephemeral=True
                )

            elif self.action == "add":
                all_maps = await load_maps()
                await interaction.followup.send(
                    f"Choose maps to add to {shortname}",
                    view=MapSelectViewForPool(shortname, all_maps, "add", interaction.user.id),
                    ephemeral=True
                )

            elif self.action == "delete":
                pool = next((p for p in pools if p.get("tournament") == shortname), None)
                maps_in_pool = pool.get("maps", []) if pool else []

                if not maps_in_pool:
                    await interaction.followup.send(
                        f"No maps in pool for {shortname} to delete.",
                        ephemeral=True
                    )
                    return

                maps_dict_list = [{"name": m, "size": ""} for m in maps_in_pool]
                await interaction.followup.send(
                    f"Choose maps to remove from {shortname}",
                    view=MapSelectViewForPool(shortname, maps_dict_list, "delete", interaction.user.id),
                    ephemeral=True
                )

        except Exception as e:
            bot_logger.error(f"Error in TournamentSelectSelect: {e}", exc_info=True)
            await interaction.followup.send(
                f"❌ An error occurred: {str(e)}",
                ephemeral=True
            )

class MapPoolListView(View):
    def __init__(
        self,
        tournament_short_name: str,
        pool_map_names: list,
        maps_lookup: dict,
        map_weeks_tournament: dict | None,
        author_id: int,
        current_index: int = 0,
    ) -> None:
        super().__init__(timeout=120)
        self.tournament = tournament_short_name
        self.pool_map_names = list(pool_map_names)
        self.maps_lookup = maps_lookup
        self.map_weeks_tournament = map_weeks_tournament or {}
        self.author_id = author_id
        self.current_index = current_index

        self.order_map: dict = {}
        self.section_order_map: dict = {}
        self.week_order_list: list = []

        if self.map_weeks_tournament:
            for section in self.map_weeks_tournament.get("sections", []):
                sec_name = section.get("name")
                sec_accum: list[str] = []
                for week in section.get("weeks", []):
                    week_label = week.get("label")
                    names = list(week.get("maps", []))
                    self.order_map[(sec_name, week_label)] = names
                    sec_accum.extend(names)
                    if week_label not in self.week_order_list:
                        self.week_order_list.append(week_label)
                self.section_order_map[sec_name] = sec_accum

        self.all_maps_pool: list[dict] = []
        pool_set = set(self.pool_map_names)
        for name in self.pool_map_names:
            base = self.maps_lookup.get(
                name,
                {"name": name, "size": "", "image_url": ""},
            ).copy()
            sec_week = None
            if self.map_weeks_tournament:
                for section in self.map_weeks_tournament.get("sections", []):
                    for week in section.get("weeks", []):
                        if name in week.get("maps", []):
                            sec_week = (section.get("name"), week.get("label"))
                            break
                    if sec_week:
                        break
            if sec_week:
                base["section"], base["week"] = sec_week
            else:
                base["section"], base["week"] = "Unknown", "Unknown"
            self.all_maps_pool.append(base)

        self.maps: list[dict] = list(self.all_maps_pool)
        self.section = "All"
        self.week = "All"
        self.update_buttons()

    def update_buttons(self) -> None:
        self.clear_items()
        self.add_item(SectionFilterSelect(self))
        self.add_item(WeekFilterSelect(self))
        if self.current_index > 0:
            self.add_item(PrevPoolMapButton(self.author_id))
        if self.current_index < max(len(self.maps) - 1, 0):
            self.add_item(NextPoolMapButton(self.author_id))
        self.add_item(SearchPoolMapButton(self.author_id))

    def apply_filters(self) -> list:
        pool_set = set(self.pool_map_names)

        # "All" filter: return all unique maps sorted by size then name
        if (self.section in ("All", None)) and (self.week in ("All", None)):
            # Sort by size first, then by name
            return sorted(
                self.all_maps_pool,
                key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower())
            )

        result_names: list[str] = []
        if self.section not in ("All", None) and self.week not in ("All", None):
            result_names = self.order_map.get((self.section, self.week), [])
        elif self.section not in ("All", None):
            result_names = self.section_order_map.get(self.section, [])
        else:
            names: list[str] = []
            for section in self.map_weeks_tournament.get("sections", []):
                for w in section.get("weeks", []):
                    if w.get("label") == self.week:
                        names.extend(w.get("maps", []))
            result_names = names

        # Use a set to track already-added maps and avoid duplicates
        seen_maps: set[str] = set()
        filtered: list[dict] = []

        for nm in result_names:
            # Skip if we've already added this map (handles duplicates in same section)
            if nm in seen_maps:
                continue

            if nm not in pool_set:
                continue

            seen_maps.add(nm)

            base = self.maps_lookup.get(
                nm,
                {"name": nm, "size": "", "image_url": ""},
            ).copy()

            if (
                    self.section not in ("All", None)
                    and self.week not in ("All", None)
            ):
                base["section"], base["week"] = self.section, self.week
            else:
                found = False
                if self.map_weeks_tournament:
                    for section in self.map_weeks_tournament.get("sections", []):
                        for week in section.get("weeks", []):
                            if nm in week.get("maps", []):
                                base["section"], base["week"] = (
                                    section.get("name"),
                                    week.get("label"),
                                )
                                found = True
                                break
                        if found:
                            break
                if not found:
                    base["section"], base["week"] = "Unknown", "Unknown"

            filtered.append(base)

        return filtered

    def get_list_text(self) -> str:
        """Generate the list of maps with current map highlighted and filter info"""
        if not self.maps:
            return "No maps available with current filters."

        lines = []

        # Add filter info at the top
        filter_info = []
        if self.section != "All":
            filter_info.append(f"Section: {self.section}")
        if self.week != "All":
            filter_info.append(f"Week: {self.week}")

        if filter_info:
            lines.append(f"**Filters:** {' | '.join(filter_info)}")
            lines.append("")  # Blank line

        # Add maps with marker
        for i, m in enumerate(self.maps):
            marker = "**►**" if i == self.current_index else "　　"
            lines.append(f"{i + 1}. {marker} **{m.get('name', 'Unknown')}** ({m.get('size', 'Unknown')})")

        return "\n".join(lines)

    def get_single_embed(self, index: int) -> discord.Embed | None:
        if not self.maps or index < 0 or index >= len(self.maps):
            return None
        m = self.maps[index]
        embed = discord.Embed(
            title=m.get("name", "Unknown"),
            description=f"Size: {m.get('size', 'Unknown')}",
            color=discord.Color.blurple(),
        )
        if m.get("image_url"):
            embed.set_image(url=m["image_url"])
        return embed

    def get_embed(self) -> discord.Embed:
        if not self.maps:
            return discord.Embed(title=f"No maps available for {self.tournament}")
        m = self.maps[self.current_index]
        embed = discord.Embed(
            title=f"Map Pool for {self.tournament}",
            description=f"**{m.get('name', 'Unknown')}** ({m.get('size', 'Unknown')})",
            color=discord.Color.blue(),
        )
        if m.get("image_url"):
            embed.set_image(url=m["image_url"])
        embed.set_footer(
            text=f"Displaying the {self.ordinal(self.current_index + 1)} Map",
        )
        return embed

    @staticmethod
    def ordinal(n: int) -> str:
        if 10 <= n % 100 <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suffix}"


class SectionFilterSelect(Select):
    def __init__(self, map_view: MapPoolListView) -> None:
        self.map_view = map_view
        sections = [s.get("name") for s in map_view.map_weeks_tournament.get("sections", [])]
        options = [
            discord.SelectOption(label="All", value="All", default=map_view.section == "All")
        ]
        options.extend(
            discord.SelectOption(label=s, value=s, default=s == map_view.section)
            for s in sections
        )
        super().__init__(
            placeholder="Filter by Section",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        selected = self.values[0]
        self.map_view.section = selected
        self.map_view.week = "All"
        self.map_view.maps = self.map_view.apply_filters()
        self.map_view.current_index = 0
        self.map_view.update_buttons()
        await interaction.response.edit_message(
            content=self.map_view.get_list_text(),
            embed=self.map_view.get_embed(),
            view=self.map_view,
        )


class WeekFilterSelect(Select):
    def __init__(self, map_view: MapPoolListView) -> None:
        self.map_view = map_view
        weeks: list[str] = []
        if self.map_view.section and self.map_view.section != "All":
            sec = next(
                (
                    s
                    for s in map_view.map_weeks_tournament.get("sections", [])
                    if s.get("name") == map_view.section
                ),
                None,
            )
            weeks = [w.get("label") for w in sec.get("weeks", [])] if sec else []
        else:
            seen: set[str] = set()
            for section in map_view.map_weeks_tournament.get("sections", []):
                for w in section.get("weeks", []):
                    lbl = w.get("label")
                    if lbl not in seen:
                        seen.add(lbl)
                        weeks.append(lbl)
        options = [
            discord.SelectOption(label="All", value="All", default=map_view.week == "All")
        ]
        options.extend(
            discord.SelectOption(label=w, value=w, default=w == map_view.week)
            for w in weeks
        )
        super().__init__(
            placeholder="Filter by Week",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        selected = self.values[0]
        self.map_view.week = selected
        self.map_view.maps = self.map_view.apply_filters()
        self.map_view.current_index = 0
        self.map_view.update_buttons()
        await interaction.response.edit_message(
            content=self.map_view.get_list_text(),
            embed=self.map_view.get_embed(),
            view=self.map_view,
        )


class SearchMapPoolModal(Modal, title="Search Map"):
    def __init__(self, mapview: MapPoolListView):
        super().__init__()
        self.mapview = mapview
        self.query = TextInput(
            label="Map Number or Name",
            placeholder="Enter map number or part of the name",
            required=True,
            max_length=100
        )
        self.add_item(self.query)

    async def on_submit(self, interaction: Interaction):
        val = self.query.value.strip()

        if val.isdigit():
            idx = int(val) - 1
            if 0 <= idx < len(self.mapview.maps):
                self.mapview.current_index = idx
                # Update buttons to reflect new position
                self.mapview.update_buttons()
            else:
                await interaction.response.send_message(
                    "Invalid map number.",
                    ephemeral=True
                )
                return
        else:
            matches = [i for i, m in enumerate(self.mapview.maps) if val.lower() in m.get("name", "").lower()]
            if not matches:
                await interaction.response.send_message(
                    f"No map found matching '{val}'.",
                    ephemeral=True
                )
                return
            self.mapview.current_index = matches[0]
            # Update buttons to reflect new position
            self.mapview.update_buttons()

        # Get the updated embed for the new map
        embed = self.mapview.get_single_embed(self.mapview.current_index)
        if not embed:
            await interaction.response.send_message(
                "No map available.",
                ephemeral=True
            )
            return

        # Update BOTH content (with new marker) and embed
        await interaction.response.edit_message(
            content=self.mapview.get_list_text(),  # This refreshes the marker!
            embed=embed,
            view=self.mapview
        )


class PrevPoolMapButton(Button):
    def __init__(self, author_id: int) -> None:
        super().__init__(style=discord.ButtonStyle.secondary, label="Prev")
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        view: MapPoolListView = self.view  # type: ignore
        if view.current_index > 0:
            view.current_index -= 1
            view.update_buttons()
            await interaction.response.edit_message(
                content=view.get_list_text(),
                embed=view.get_embed(),
                view=view,
            )


class NextPoolMapButton(Button):
    def __init__(self, author_id: int) -> None:
        super().__init__(style=discord.ButtonStyle.secondary, label="Next")
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        view: MapPoolListView = self.view  # type: ignore
        if view.current_index < len(view.maps) - 1:
            view.current_index += 1
            view.update_buttons()
            await interaction.response.edit_message(
                content=view.get_list_text(),
                embed=view.get_embed(),
                view=view,
            )


class SearchPoolMapButton(Button):
    def __init__(self, author_id: int) -> None:
        super().__init__(style=discord.ButtonStyle.primary, label="Search Map")
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this button.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(SearchMapPoolModal(self.view))  # type: ignore


class MapSelectViewForPool(View):
    def __init__(
        self,
        tournament: str,
        maps: list,
        action: str,
        author_id: int | None = None,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=120)
        self.tournament = tournament
        self.action = action
        self.author_id = author_id
        self.page = page
        self.per_page = 25
        self.maps = sorted(
            maps,
            key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower()),
        )
        self.total_pages = max((len(self.maps) - 1) // self.per_page + 1, 1)

        start = page * self.per_page
        end = start + self.per_page
        maps_slice = self.maps[start:end]
        self.add_item(MapSelectForPool(tournament, maps_slice, action, author_id))
        if page > 0:
            self.add_item(PrevPageButton(author_id))
        if end < len(self.maps):
            self.add_item(NextPageButton(author_id))


class MapSelectForPool(Select):
    def __init__(
        self,
        tournament: str,
        maps: list,
        action: str,
        author_id: int | None = None,
    ) -> None:
        self.tournament = tournament
        self.action = action
        self.author_id = author_id
        options = [
            discord.SelectOption(
                label=m.get("name", "Unnamed Map"),
                description=m.get("size", "Unknown"),
                value=m.get("name", "Unnamed Map"),
            )
            for m in maps
        ]
        super().__init__(
            placeholder="Select Maps",
            options=options,
            min_values=1,
            max_values=len(options),
        )

    async def callback(self, interaction: Interaction) -> None:
        if self.author_id and interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "You can't use this dropdown.",
                ephemeral=True,
            )
            return

        pools = await load_tournament_maps()
        pool = next((p for p in pools if p.get("tournament") == self.tournament), None)
        if not pool:
            pool = {"tournament": self.tournament, "maps": []}
            pools.append(pool)

        if self.action == "add":
            for name in self.values:
                if name not in pool["maps"]:
                    pool["maps"].append(name)
            await save_tournament_maps(pools)
            await interaction.response.send_message(
                f"Added maps to {self.tournament}: {', '.join(self.values)}",
                ephemeral=True,
            )
        elif self.action == "delete":
            pool["maps"] = [m for m in pool["maps"] if m not in self.values]
            await save_tournament_maps(pools)
            await interaction.response.send_message(
                f"Removed maps from {self.tournament}: {', '.join(self.values)}",
                ephemeral=True,
            )

# ============================================================
# MAP WEEKS (/mapweeks)
# ============================================================

class WeekNameModal(Modal, title="Name the Week Block"):
    def __init__(self, tournament: str, section_name: str, selected_maps: list[str]) -> None:
        super().__init__()
        self.tournament = tournament
        self.section_name = section_name
        self.selected_maps = selected_maps
        self.week_label = TextInput(
            label="Week Label",
            placeholder="e.g., Week 1 - Week 3",
            max_length=50,
        )
        self.add_item(self.week_label)

    async def on_submit(self, interaction: Interaction) -> None:
        map_weeks = await load_map_weeks()
        entry = next(
            (e for e in map_weeks if e.get("tournament") == self.tournament),
            None,
        )
        if not entry:
            entry = {"tournament": self.tournament, "sections": []}
            map_weeks.append(entry)
        section = next(
            (s for s in entry["sections"] if s.get("name") == self.section_name),
            None,
        )
        if not section:
            section = {"name": self.section_name, "weeks": []}
            entry["sections"].append(section)
        label = self.week_label.value.strip()
        if any(w.get("label") == label for w in section["weeks"]):
            await interaction.response.send_message(
                f"Week label already exists in section {self.section_name}.",
                ephemeral=True,
            )
            return
        section["weeks"].append(
            {
                "label": label,
                "maps": self.selected_maps,
                "graphics": [],
            }
        )
        await save_map_weeks(map_weeks)
        await interaction.response.send_message(
            f"Added {label} to section {self.section_name}:\n"
            + "\n".join(f"- {m}" for m in self.selected_maps),
            ephemeral=True,
        )


class EditWeekModal(Modal, title="Edit Week Label"):
    def __init__(self, tournament: str, section_name: str, old_label: str) -> None:
        super().__init__()
        self.tournament = tournament
        self.section_name = section_name
        self.old_label = old_label
        self.new_label = TextInput(
            label="New Label",
            placeholder="e.g., Week 2",
            default=old_label,
            max_length=50,
        )
        self.add_item(self.new_label)

    async def on_submit(self, interaction: Interaction) -> None:
        map_weeks = await load_map_weeks()
        entry = next(
            (e for e in map_weeks if e.get("tournament") == self.tournament),
            None,
        )
        section = next(
            (s for s in entry["sections"] if s.get("name") == self.section_name),
            None,
        )
        label = self.new_label.value.strip()
        if any(
            w.get("label") == label and w.get("label") != self.old_label
            for w in section["weeks"]
        ):
            await interaction.response.send_message(
                "Week label already exists.",
                ephemeral=True,
            )
            return
        current_maps = []
        for w in section["weeks"]:
            if w.get("label") == self.old_label:
                w["label"] = label
                current_maps = w.get("maps", [])
                break
        await save_map_weeks(map_weeks)

        # ✅ FIX: Load tournament maps here (async context) and pass down
        pools = await load_tournament_maps()
        pool = next((p for p in pools if p.get("tournament") == self.tournament), None)
        maps_options = pool.get("maps", []) if pool else []

        await interaction.response.send_message(
            f"Renamed week to {label}. Now edit maps:",
            view=EditWeekMapsView(
                self.tournament,
                self.section_name,
                label,
                current_maps,
                interaction.user.id,
                maps_options,  # ✅ Pass it in
            ),
            ephemeral=True,
        )


class EditWeekMapsSelect(Select):
    def __init__(
        self,
        tournament: str,
        section_name: str,
        week_label: str,
        current_maps: list[str],
        author_id: int,
        maps_options: list,  # ✅ Received from caller instead of loaded here
    ) -> None:
        self.tournament = tournament
        self.section_name = section_name
        self.week_label = week_label
        self.author_id = author_id

        # ✅ FIX: No async call here — data is passed in directly
        if not maps_options:
            options = [
                discord.SelectOption(
                    label="No maps found",
                    description="Add maps first",
                )
            ]
            min_val, max_val = 1, 1
        else:
            options = [
                discord.SelectOption(
                    label=str(m),
                    value=str(m),
                    default=str(m) in current_maps,
                )
                for m in maps_options
            ]
            min_val, max_val = 1, len(options)
        super().__init__(
            placeholder="Select maps for this week...",
            options=options,
            min_values=min_val,
            max_values=max_val,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        selected_maps = self.values
        map_weeks = await load_map_weeks()
        entry = next(
            (e for e in map_weeks if e.get("tournament") == self.tournament),
            None,
        )
        section = next(
            (s for s in entry["sections"] if s.get("name") == self.section_name),
            None,
        )
        for w in section["weeks"]:
            if w.get("label") == self.week_label:
                w["maps"] = selected_maps
                break
        await save_map_weeks(map_weeks)
        await interaction.response.send_message(
            f"Updated maps for week {self.week_label}:\n"
            + "\n".join(f"- {m}" for m in selected_maps),
            ephemeral=True,
        )


class EditWeekMapsView(View):
    def __init__(
        self,
        tournament: str,
        section_name: str,
        week_label: str,
        current_maps: list[str],
        author_id: int,
        maps_options: list,  # ✅ New parameter, passed through to Select
    ) -> None:
        super().__init__(timeout=120)
        self.add_item(
            EditWeekMapsSelect(
                tournament,
                section_name,
                week_label,
                current_maps,
                author_id,
                maps_options,  # ✅ Pass it down
            )
        )

class MapMultiSelect(Select):
    def __init__(self, tournament: str, section_name: str, author_id: int, maps_options: list) -> None:
        self.tournament = tournament
        self.section_name = section_name
        self.author_id = author_id
        if not maps_options:
            options = [discord.SelectOption(label="No maps found", description="Add maps first")]
            min_val, max_val = 1, 1
        else:
            options = [discord.SelectOption(label=str(m), value=str(m)) for m in maps_options]
            min_val, max_val = 1, len(options)
        super().__init__(placeholder="Select maps for this week block...", options=options, min_values=min_val, max_values=max_val)

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your menu.", ephemeral=True)
            return
        selected_maps = self.values
        await interaction.response.send_modal(WeekNameModal(self.tournament, self.section_name, selected_maps))

class MapMultiSelectView(View):
    def __init__(self, tournament: str, section_name: str, author_id: int, maps_options: list) -> None:
        super().__init__(timeout=120)
        self.add_item(MapMultiSelect(tournament, section_name, author_id, maps_options))

class MapWeeksTournamentDropdown(Select):
    def __init__(self, tournaments: list[dict], author_id: int) -> None:
        self.tournaments = tournaments
        self.author_id = author_id
        options = [
            discord.SelectOption(
                label=str(t["short_name"]),
                value=str(t["short_name"]),
                description=str(t.get("full_name", "No name")),
            )
            for t in tournaments
        ]
        super().__init__(
            placeholder="Select a tournament...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        tournament = next(
            (t for t in self.tournaments if t["short_name"] == self.values[0]),
            None,
        )
        if not tournament:
            await interaction.response.send_message(
                "Tournament not found.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"Selected tournament {tournament['short_name']}. Choose a section:",
            view=MapWeeksSectionDropdownView(tournament, self.author_id),
            ephemeral=True,
        )


class MapWeeksDropdownView(View):
    def __init__(self, tournaments: list[dict], author_id: int) -> None:
        super().__init__(timeout=60)
        self.add_item(MapWeeksTournamentDropdown(tournaments, author_id))


class MapWeeksSectionDropdown(Select):
    def __init__(self, tournament: dict, author_id: int) -> None:
        self.tournament = tournament
        self.author_id = author_id
        sections = tournament.get("sections", [])
        if sections:
            options = [
                discord.SelectOption(
                    label=str(sec["name"]),
                    value=str(sec["name"]),
                    description=f"Section {i+1}"
                )
                for i, sec in enumerate(sections)
            ]
        else:
            options = [
                discord.SelectOption(
                    label="No sections found",
                    value="none",
                    description="Add sections first",
                )
            ]
        super().__init__(
            placeholder="Select a section...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        if self.values[0] == "none":
            await interaction.response.send_message(
                "No sections available.",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            content=f"Selected section {self.values[0]}. Choose action:",
            view=WeekActionChoiceView(self.tournament, self.values[0], self.author_id),
        )


class MapWeeksSectionDropdownView(View):
    def __init__(self, tournament: dict, author_id: int) -> None:
        super().__init__(timeout=60)
        self.add_item(MapWeeksSectionDropdown(tournament, author_id))


class WeekActionChoiceDropdown(Select):
    def __init__(self, tournament: dict, section_name: str, author_id: int) -> None:
        self.tournament = tournament
        self.section_name = section_name
        self.author_id = author_id
        options = [
            discord.SelectOption(
                label="Add Week",
                description="Create a new week block",
                value="addweek",
            ),
            discord.SelectOption(
                label="Edit Week",
                description="Rename an existing week",
                value="editweek",
            ),
            discord.SelectOption(
                label="Delete Week",
                description="Remove an existing week",
                value="deleteweek",
            ),
        ]
        super().__init__(
            placeholder="Choose an action...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        choice = self.values[0]
        if choice == "addweek":
            pools = await load_tournament_maps()
            pool = next((p for p in pools if p.get("tournament") == self.tournament["shortname"]), None)
            maps_options = pool.get("maps", []) if pool else []
            await interaction.response.edit_message(
                content=f"Adding week to section {self.section_name}. Pick maps:",
                view=MapMultiSelectView(self.tournament["shortname"], self.section_name, self.author_id, maps_options)
            )
        else:
            map_weeks = await load_map_weeks()
            await interaction.response.edit_message(
                content=f"Select a week to {'edit' if choice == 'editweek' else 'delete'}",
                view=WeekManagementView(self.tournament["shortname"], self.section_name, self.author_id, action=choice,
                                        map_weeks=map_weeks),
            )

class WeekActionChoiceView(View):
    def __init__(self, tournament: dict, section_name: str, author_id: int) -> None:
        super().__init__(timeout=120)
        self.add_item(WeekActionChoiceDropdown(tournament, section_name, author_id))


class WeekManagementDropdown(Select):
    def __init__(
        self, tournament: str, section_name: str, author_id: int, action: str = "editweek", map_weeks: list = None
    ) -> None:
        self.tournament = tournament
        self.section_name = section_name
        self.author_id = author_id
        self.action = action
        map_weeks = map_weeks or []
        entry = next((e for e in map_weeks if e.get("tournament") == tournament), None)
        section = next((s for s in entry["sections"] if s.get("name") == section_name), None) if entry else None
        weeks = section.get("weeks", []) if section else []
        if weeks:
            options = [discord.SelectOption(label=str(w["label"]), value=str(w["label"]), description=f"{len(w.get('maps', []))} maps") for w in weeks]
        else:
            options = [discord.SelectOption(label="No weeks found", value="none", description="Add weeks first")]
        super().__init__(placeholder="Select a week...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        if self.values[0] == "none":
            await interaction.response.send_message(
                "No weeks found.",
                ephemeral=True,
            )
            return
        selected_label = self.values[0]
        await interaction.response.edit_message(
            content=f"{'Edit' if self.action == 'editweek' else 'Delete'} week {selected_label}",
            view=WeekActionView(
                self.tournament,
                self.section_name,
                selected_label,
                self.author_id,
                mode="delete" if self.action == "deleteweek" else "edit",
            ),
        )


class WeekManagementView(View):
    def __init__(
        self, tournament: str, section_name: str, author_id: int, action: str = "editweek", map_weeks: list = None
    ) -> None:
        super().__init__(timeout=120)
        self.add_item(WeekManagementDropdown(tournament, section_name, author_id, action, map_weeks))

class WeekActionView(View):
    def __init__(
        self,
        tournament: str,
        section_name: str,
        week_label: str,
        author_id: int,
        mode: str = "edit",
    ) -> None:
        super().__init__(timeout=120)
        self.tournament = tournament
        self.section_name = section_name
        self.week_label = week_label
        self.author_id = author_id
        self.mode = mode
        if mode == "edit":
            self.add_item(
                EditLabelButton(tournament, section_name, week_label, author_id)
            )
            self.add_item(
                DeleteWeekButton(tournament, section_name, week_label, author_id)
            )
        else:
            self.add_item(
                DeleteWeekButton(tournament, section_name, week_label, author_id)
            )


class EditLabelButton(Button):
    def __init__(
        self,
        tournament: str,
        section_name: str,
        week_label: str,
        author_id: int,
    ) -> None:
        super().__init__(label="Edit Label/Maps", style=discord.ButtonStyle.primary)
        self.tournament = tournament
        self.section_name = section_name
        self.week_label = week_label
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your button.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            EditWeekModal(self.tournament, self.section_name, self.week_label)
        )


class DeleteWeekButton(Button):
    def __init__(
        self,
        tournament: str,
        section_name: str,
        week_label: str,
        author_id: int,
    ) -> None:
        super().__init__(label="Delete Week", style=discord.ButtonStyle.danger)
        self.tournament = tournament
        self.section_name = section_name
        self.week_label = week_label
        self.author_id = author_id

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your button.",
                ephemeral=True,
            )
            return
        map_weeks = await load_map_weeks()
        entry = next(
            (e for e in map_weeks if e.get("tournament") == self.tournament),
            None,
        )
        if not entry:
            await interaction.response.send_message(
                "Tournament not found.",
                ephemeral=True,
            )
            return
        section = next(
            (s for s in entry["sections"] if s.get("name") == self.section_name),
            None,
        )
        if not section:
            await interaction.response.send_message(
                "Section not found.",
                ephemeral=True,
            )
            return
        section["weeks"] = [
            w for w in section["weeks"] if w.get("label") != self.week_label
        ]
        await save_map_weeks(map_weeks)
        await interaction.response.send_message(
            f"Deleted {self.week_label}.",
            ephemeral=True,
        )


# ============================================================
# GRAPHICS (/graphics) - from original (preserved)
# ============================================================

class GraphicsTournamentDropdown(Select):
    def __init__(self, tournaments: list[str], author_id: int) -> None:
        self.author_id = author_id
        options = [
            discord.SelectOption(label=t, value=t) for t in tournaments
        ]
        super().__init__(
            placeholder="Select a tournament...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        map_weeks = await load_map_weeks()
        entry = next(
            (e for e in map_weeks if e.get("tournament") == self.values[0]),
            None,
        )
        if not entry or not entry.get("sections"):
            await interaction.response.send_message(
                "No sections found.",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            content=f"Selected {self.values[0]}. Choose section:",
            view=GraphicsSectionDropdownView(entry, self.author_id),
        )


class GraphicsTournamentDropdownView(View):
    def __init__(self, tournaments: list[str], author_id: int) -> None:
        super().__init__(timeout=60)
        self.add_item(GraphicsTournamentDropdown(tournaments, author_id))


class GraphicsSectionDropdown(Select):
    def __init__(self, entry: dict, author_id: int) -> None:
        self.entry = entry
        self.author_id = author_id
        options = [
            discord.SelectOption(label=s["name"], value=s["name"])
            for s in entry.get("sections", [])
        ]
        super().__init__(
            placeholder="Select section...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        section = next(
            (s for s in self.entry.get("sections", []) if s["name"] == self.values[0]),
            None,
        )
        if not section or not section.get("weeks"):
            await interaction.response.send_message(
                "No weeks found.",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            content=f"Section {self.values[0]} selected. Choose week:",
            view=GraphicsWeekDropdownView(self.entry, section, self.author_id),
        )


class GraphicsSectionDropdownView(View):
    def __init__(self, entry: dict, author_id: int) -> None:
        super().__init__(timeout=60)
        self.add_item(GraphicsSectionDropdown(entry, author_id))


class GraphicsWeekDropdown(Select):
    def __init__(self, entry: dict, section: dict, author_id: int) -> None:
        self.entry = entry
        self.section = section
        self.author_id = author_id
        options = [
            discord.SelectOption(label=w["label"], value=w["label"])
            for w in section.get("weeks", [])
        ]
        super().__init__(
            placeholder="Select week...",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your menu.",
                ephemeral=True,
            )
            return
        week_label = self.values[0]
        map_weeks = await load_map_weeks()
        entry_data = next((e for e in map_weeks if e.get("tournament") == self.entry["tournament"]), None)
        section_data = next((s for s in entry_data.get("sections", []) if s.get("name") == self.section.get("name")),
                            None) if entry_data else None
        week = next((w for w in section_data.get("weeks", []) if w.get("label") == week_label),
                    None) if section_data else None
        graphics = week.get("graphics", []) if week else []
        await interaction.response.edit_message(
            content=f"Manage graphics for {week_label}",
            view=GraphicsActionView(self.entry, self.section, week_label, self.author_id, graphics),
        )

class GraphicsWeekDropdownView(View):
    def __init__(self, entry: dict, section: dict, author_id: int) -> None:
        super().__init__(timeout=60)
        self.add_item(GraphicsWeekDropdown(entry, section, author_id))


class GraphicsSelect(Select):
    def __init__(
        self, entry: dict, section: dict, week_label: str, author_id: int, graphics: list
    ) -> None:
        self.entry = entry
        self.section = section
        self.week_label = week_label
        self.author_id = author_id
        if graphics:
            options = [discord.SelectOption(label=os.path.basename(path), value=path) for path in graphics]
        else:
            options = [discord.SelectOption(label="No graphics uploaded yet", value="none", default=True)]
        super().__init__(placeholder="Select a graphic...", options=options, min_values=1, max_values=len(options))

    async def callback(self, interaction: Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Not your selector.",
                ephemeral=True,
            )
            return
        value = self.values[0]
        if value == "none":
            await interaction.response.send_message(
                "No graphics to display.",
                ephemeral=True,
            )
            return
        file_path = os.path.join(GRAPHICS_DIR, value)
        if os.path.exists(file_path):
            await interaction.response.send_message(file=discord.File(file_path))
        else:
            await interaction.response.send_message(
                "Graphic file not found.",
                ephemeral=True,
            )


class GraphicsActionView(View):
    def __init__(self, entry: dict, section: dict, week_label: str, author_id: int, graphics: list = None) -> None:
        super().__init__(timeout=120)
        self.add_item(GraphicsSelect(entry, section, week_label, author_id, graphics or []))

# ============================================================
# VOTING VIEWS (ported from Bot B)
# ============================================================

class VoteMapView(discord.ui.View):
    """Public map viewer for voting - browse only."""

    def __init__(self, maps: list, vote_id: str, max_votes: int, current_index: int = 0):
        super().__init__(timeout=None)
        self.all_maps = sorted(
            maps,
            key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower()),
        )
        self.vote_id = vote_id
        self.max_votes = max_votes
        self.current_index = current_index
        self.maps_per_page = 25
        self.current_page = 0

        if self.all_maps:
            self.current_page = self.current_index // self.maps_per_page

        self._rebuild_items()

    def get_total_pages(self) -> int:
        if not self.all_maps:
            return 1
        return (len(self.all_maps) - 1) // self.maps_per_page + 1

    def get_page_maps(self) -> list:
        start_idx = self.current_page * self.maps_per_page
        end_idx = start_idx + self.maps_per_page
        return self.all_maps[start_idx:end_idx]

    def _rebuild_items(self):
        self.clear_items()
        self.add_item(StartVotingButton(self.vote_id))
        self.add_item(RefreshPollButton(self.vote_id))

        # Row 1: Map navigation
        if self.all_maps:
            if self.current_index > 0:
                self.add_item(VotePrevMapButton(self.vote_id))  # ← Pass vote_id
            if self.current_index < len(self.all_maps) - 1:
                self.add_item(VoteNextMapButton(self.vote_id))  # ← Pass vote_id

        # Row 2: Page navigation
        if self.all_maps:
            total_pages = self.get_total_pages()
            if total_pages > 1:
                if self.current_page > 0:
                    self.add_item(VotePrevPageButton(self.vote_id))  # ← Pass vote_id
                if self.current_page < total_pages - 1:
                    self.add_item(VoteNextPageButton(self.vote_id))  # ← Pass vote_id

    def get_embed(self) -> discord.Embed:
        if not self.all_maps:
            return discord.Embed(
                title="🗳️ Map Voting",
                description="No maps available.",
                color=discord.Color.orange()
            )

        m = self.all_maps[self.current_index]
        desc_lines = []
        desc_lines.append(f"**Vote for {self.max_votes} maps**")
        desc_lines.append('- Click **"Start Voting"** to submit your votes')
        desc_lines.append("")

        page_maps = self.get_page_maps()
        start_idx = self.current_page * self.maps_per_page
        total_pages = self.get_total_pages()
        desc_lines.append(f"**📄 Page {self.current_page + 1} of {total_pages}**")
        desc_lines.append("")

        for i, mp in enumerate(page_maps):
            actual_idx = start_idx + i
            marker = "**►**" if actual_idx == self.current_index else "   "
            desc_lines.append(
                f"{actual_idx + 1}. {marker} **{mp.get('name', 'Unknown')}** ({mp.get('size', 'Unknown')})"
            )

            embed = discord.Embed(
                title=f"🗳 Poll: {self.vote_id}",
                description="\n".join(desc_lines),
                color=discord.Color.green(),
            )

        if m.get("image_url"):
            embed.set_image(url=m["image_url"])

        embed.set_footer(
            text=f"Viewing map {self.current_index + 1} of {len(self.all_maps)} • "
                 f"Page {self.current_page + 1}/{total_pages} • Poll: {self.vote_id}"  # ← CHANGED
        )

        return embed


class UserVotingView(discord.ui.View):
    """Private (ephemeral) voting interface for individual users."""

    def __init__(self, maps: list, vote_id: str, max_votes: int, initial_selections: list = None):
        super().__init__(timeout=300)  # 5 minutes
        self.all_maps = maps
        self.vote_id = vote_id
        self.max_votes = max_votes
        self.selected_votes = initial_selections if initial_selections else []  # ← CHANGED
        self.current_page = 0
        self.maps_per_page = 25

        self._rebuild_items()

    def get_total_pages(self) -> int:
        return (len(self.all_maps) - 1) // self.maps_per_page + 1

    def _rebuild_items(self):
        self.clear_items()
        self.add_item(UserMapVoteSelect(self))
        self.add_item(UserSubmitVotesButton())

        total_pages = self.get_total_pages()
        if total_pages > 1:
            if self.current_page > 0:
                self.add_item(UserVotePrevPageButton())
            if self.current_page < total_pages - 1:
                self.add_item(UserVoteNextPageButton())

    def get_embed(self) -> discord.Embed:
        desc_lines = []
        desc_lines.append(f"**Select {self.max_votes} maps from the dropdown below**")
        desc_lines.append(f"**Currently selected: {len(self.selected_votes)}/{self.max_votes}**")
        desc_lines.append("")

        # Show selected maps
        if self.selected_votes:
            desc_lines.append("**Your selections:**")
            for idx in sorted(self.selected_votes):
                desc_lines.append(f"✅ {idx + 1}. **{self.all_maps[idx].get('name', 'Unknown')}**")
        else:
            desc_lines.append("_No maps selected yet_")

        embed = discord.Embed(
            title="🗳️ Your Vote",
            description="\n".join(desc_lines),
            color=discord.Color.blue()
        )

        total_pages = self.get_total_pages()
        embed.set_footer(text=f"Page {self.current_page + 1}/{total_pages} • Total maps: {len(self.all_maps)}")

        return embed


class RefreshPollButton(discord.ui.Button):
    """Button to refresh poll view after bot restart - PERSISTENT."""

    def __init__(self, poll_name: str):
        super().__init__(
            label="🔄 Refresh",
            style=discord.ButtonStyle.secondary,
            custom_id=f"refresh_poll:{poll_name}",
            row=1
        )
        self.poll_name = poll_name

    async def callback(self, interaction: discord.Interaction):
        # Reload poll data from file
        all_votes = await load_votes()

        if self.poll_name not in all_votes:
            await interaction.response.send_message(
                f"❌ Poll '**{self.poll_name}**' not found or has been deleted!",
                ephemeral=True
            )
            return

        poll_data = all_votes[self.poll_name]

        # Reconstruct map list from stored data
        all_maps = await load_maps()
        available_map_names = poll_data.get("available_maps", [])
        maps = [m for m in all_maps if m.get("name") in available_map_names]
        maps = sorted(maps, key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower()))
        max_votes = poll_data.get("max_votes", 7)

        # Create fresh VoteMapView with working buttons
        vote_view = VoteMapView(maps, self.poll_name, max_votes)

        # Create new persistent view with both buttons
        persistent_view = PollView(self.poll_name)

        # Merge the views - add VoteMapView buttons to PollView
        # We'll do this by editing the message with VoteMapView, but keeping PollView persistent buttons

        await interaction.response.edit_message(
            embed=vote_view.get_embed(),
            view=vote_view  # Replace with fresh view that has all working buttons
        )

        await interaction.followup.send(
            "✅ Poll refreshed! All navigation buttons are now active.",
            ephemeral=True
        )


class PollView(discord.ui.View):
    """Persistent view for poll with voting button."""

    def __init__(self, poll_name: str):
        super().__init__(timeout=None)  # Persistent
        self.poll_name = poll_name
        self.add_item(StartVotingButton(poll_name))
        self.add_item(RefreshPollButton(poll_name))


class StartVotingButton(discord.ui.Button):
    """Button to open private voting interface - PERSISTENT."""

    def __init__(self, vote_id: str):
        super().__init__(
            label="🗳️ Start Voting",
            style=discord.ButtonStyle.success,
            custom_id=f"start_voting:{vote_id}",  # ← Makes it persistent
            row=0
        )
        self.vote_id = vote_id

    async def callback(self, interaction: discord.Interaction):
        # Reload poll data from file
        all_votes = await load_votes()

        if self.vote_id not in all_votes:
            await interaction.response.send_message(
                f"❌ Poll '**{self.vote_id}**' not found or has been deleted!",
                ephemeral=True
            )
            return

        poll_data = all_votes[self.vote_id]
        poll_status = poll_data.get("status", "active")

        if poll_status == "closed":
            await interaction.response.send_message(
                f"❌ This poll has been closed by an administrator.\n"
                f"Use `/voteresults {self.vote_id}` to view the results.",
                ephemeral=True
            )
            return

        # Reconstruct map list from stored data
        all_maps = await load_maps()
        available_map_names = poll_data.get("available_maps", [])
        maps = [m for m in all_maps if m.get("name") in available_map_names]
        maps = sorted(maps, key=lambda m: (m.get("size", "").lower(), m.get("name", "").lower()))
        max_votes = poll_data.get("max_votes", 7)

        # Check if user has previously voted
        user_key = str(interaction.user.id)
        previous_selections = []

        if user_key in poll_data["votes"]:
            # Get their previous map names
            previous_map_names = poll_data["votes"][user_key]["maps"]
            # Convert map names back to indices
            for map_name in previous_map_names:
                for i, m in enumerate(maps):
                    if m.get("name") == map_name:
                        previous_selections.append(i)
                        break

        # Open ephemeral voting interface with previous selections
        user_view = UserVotingView(maps, self.vote_id, max_votes, previous_selections)
        await interaction.response.send_message(
            embed=user_view.get_embed(),
            view=user_view,
            ephemeral=True
        )


class UserMapVoteSelect(discord.ui.Select):
    """Checkbox dropdown for user's private voting."""

    def __init__(self, user_view: UserVotingView):
        self.user_view = user_view

        # Get maps for current page
        start_idx = user_view.current_page * user_view.maps_per_page
        end_idx = min(start_idx + user_view.maps_per_page, len(user_view.all_maps))
        page_maps = user_view.all_maps[start_idx:end_idx]

        options = []
        for i, m in enumerate(page_maps):
            actual_idx = start_idx + i
            is_selected = actual_idx in user_view.selected_votes

            options.append(
                discord.SelectOption(
                    label=f"{actual_idx + 1}. {m.get('name', 'Unknown')}",
                    value=f"{actual_idx}:{m.get('name', 'Unknown')}",
                    description=m.get('size', 'Unknown'),
                    emoji="✅" if is_selected else None,
                    default=is_selected
                )
            )

        selected_count = len(user_view.selected_votes)
        remaining = user_view.max_votes - selected_count
        page_selected = len([i for i in user_view.selected_votes if start_idx <= i < end_idx])
        max_selectable = min(remaining + page_selected, len(options))

        super().__init__(
            placeholder=f"Select maps ({selected_count}/{user_view.max_votes} selected)",
            options=options,
            min_values=0,
            max_values=max(1, max_selectable),
            custom_id=f"map_vote_select:{user_view.vote_id}",
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        view: UserVotingView = self.view
        # Get maps for current page
        page_start = view.current_page * view.maps_per_page
        page_end = min(page_start + view.maps_per_page, len(view.all_maps))
        view.selected_votes = [v for v in view.selected_votes if not (page_start <= v < page_end)]
        # Parse new selections from dropdown values
        new_selections = []
        for v in self.values:
            idx = int(v.split(":")[0])
            new_selections.append(idx)
        # Merge new selections in
        view.selected_votes = view.selected_votes + new_selections
        # Enforce limit
        if len(view.selected_votes) > view.max_votes:
            await interaction.response.send_message(f"You can only select {view.max_votes} maps total.", ephemeral=True)
            view.selected_votes = view.selected_votes[:view.max_votes]
            return
        view._rebuild_items()
        await interaction.response.edit_message(embed=view.get_embed(), view=view)


class UserSubmitVotesButton(discord.ui.Button):
    """Submit button for private voting."""

    def __init__(self):
        super().__init__(label="✅ Submit My Vote", style=discord.ButtonStyle.success, row=1)

    async def callback(self, interaction: discord.Interaction):
        view: UserVotingView = self.view

        if len(view.selected_votes) != view.max_votes:
            await interaction.response.send_message(
                f"❌ You must select exactly {view.max_votes} maps. You have {len(view.selected_votes)} selected.",
                ephemeral=True
            )
            return

        # Save vote
        selected_maps = [view.all_maps[i].get("name", "Unknown") for i in sorted(view.selected_votes)]

        all_votes = await load_votes()

        if view.vote_id not in all_votes:
            all_votes[view.vote_id] = {
                "created_at": datetime.utcnow().isoformat(),
                "available_maps": [m.get("name") for m in view.all_maps],
                "max_votes": view.max_votes,
                "status": "active",
                "votes": {}
            }

        user_key = str(interaction.user.id)
        previous_vote = all_votes[view.vote_id]["votes"].get(user_key)

        all_votes[view.vote_id]["votes"][user_key] = {
            "user_id": interaction.user.id,
            "maps": selected_maps,
            "voted_at": datetime.utcnow().isoformat()
        }

        await save_votes(all_votes)

        vote_list = "\n".join([f"• {m}" for m in selected_maps])

        if previous_vote:
            await interaction.response.edit_message(
                embed=discord.Embed(
                    title="✅ Vote Updated!",
                    description=f"**You voted for:**\n{vote_list}\n-# *Your previous vote has been replaced.*",
                    color=discord.Color.green()
                ),
                view=None
            )
        else:
            await interaction.response.edit_message(
                embed=discord.Embed(
                    title="✅ Vote Recorded!",
                    description=f"**You voted for:**\n{vote_list}\n-# *You can change your vote anytime by clicking 'Start Voting' again.*",
                    color=discord.Color.green()
                ),
                view=None
            )


class UserVotePrevPageButton(discord.ui.Button):
    """Previous page for user voting."""

    def __init__(self):
        super().__init__(label="◀ Prev Page", style=discord.ButtonStyle.secondary, row=2)

    async def callback(self, interaction: discord.Interaction):
        view: UserVotingView = self.view
        if view.current_page > 0:
            view.current_page -= 1
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class UserVoteNextPageButton(discord.ui.Button):
    """Next page for user voting."""

    def __init__(self):
        super().__init__(label="Next Page ▶", style=discord.ButtonStyle.secondary, row=2)

    async def callback(self, interaction: discord.Interaction):
        view: UserVotingView = self.view
        if view.current_page < view.get_total_pages() - 1:
            view.current_page += 1
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


# ============================================================
# UI COMPONENTS - Regular Viewing
# ============================================================

class SizeMultiSelect(discord.ui.Select):
    """Multi-select dropdown to filter by multiple sizes."""

    def __init__(self, map_view: ViewMapView):
        self.map_view = map_view
        sizes = sorted({m.get("size", "Unknown") for m in map_view.all_maps if m.get("size")})

        options = []
        for size in sizes[:25]:
            count = len([m for m in map_view.all_maps if m.get("size") == size])
            is_selected = size in map_view.selected_sizes
            options.append(
                discord.SelectOption(
                    label=size,
                    value=size,
                    description=f"{count} maps",
                    emoji="✅" if is_selected else None,
                    default=is_selected
                )
            )

        if not options:
            options.append(discord.SelectOption(label="No sizes available", value="none"))

        placeholder = f"Filter by size ({len(map_view.selected_sizes)} selected)" if map_view.selected_sizes else "Filter by size (all)"

        super().__init__(
            placeholder=placeholder,
            options=options,
            min_values=0,
            max_values=len(options) if options[0].value != "none" else 1,
            custom_id="size_filter_select",
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        view: ViewMapView = self.view

        if "none" in self.values:
            await interaction.response.send_message("No sizes available to filter.", ephemeral=True)
            return

        view.selected_sizes = self.values
        view.filtered_maps = view.apply_filters()
        view.current_index = 0
        view.current_page = 0
        view._rebuild_items()
        await interaction.response.edit_message(embed=view.get_embed(), view=view)

class VotePrevMapButton(discord.ui.Button):
    def __init__(self, poll_id: str):
        super().__init__(
            label="◀ Prev Map",
            style=discord.ButtonStyle.secondary,
            custom_id=f"vote_prev_map:{poll_id}",
            row=2
        )
        self.poll_id = poll_id

    async def callback(self, interaction: discord.Interaction):
        view: VoteMapView = self.view
        if view.current_index > 0:
            view.current_index -= 1
            view.current_page = view.current_index // view.maps_per_page
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class VoteNextMapButton(discord.ui.Button):
    def __init__(self, poll_id: str):
        super().__init__(
            label="Next Map ▶",
            style=discord.ButtonStyle.secondary,
            custom_id=f"vote_next_map:{poll_id}",
            row=2
        )
        self.poll_id = poll_id

    async def callback(self, interaction: discord.Interaction):
        view: VoteMapView = self.view
        if view.current_index < len(view.all_maps) - 1:
            view.current_index += 1
            view.current_page = view.current_index // view.maps_per_page
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class VotePrevPageButton(discord.ui.Button):
    def __init__(self, poll_id: str):  # ← Add poll_id parameter
        super().__init__(
            label="◀ Prev Page",
            style=discord.ButtonStyle.primary,
            custom_id=f"vote_prev_page:{poll_id}",  # ← Make unique per poll
            row=3
        )
        self.poll_id = poll_id  # ← Store it

    async def callback(self, interaction: discord.Interaction):
        view: VoteMapView = self.view
        if view.current_page > 0:
            view.current_page -= 1
            view.current_index = view.current_page * view.maps_per_page
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class VoteNextPageButton(discord.ui.Button):
    def __init__(self, poll_id: str):  # ← Add poll_id parameter
        super().__init__(
            label="Next Page ▶",
            style=discord.ButtonStyle.primary,
            custom_id=f"vote_next_page:{poll_id}",  # ← Make unique per poll
            row=3
        )
        self.poll_id = poll_id  # ← Store it

    async def callback(self, interaction: discord.Interaction):
        view: VoteMapView = self.view
        total_pages = view.get_total_pages()
        if view.current_page < total_pages - 1:
            view.current_page += 1
            view.current_index = view.current_page * view.maps_per_page
            view._rebuild_items()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)

class VoterDetailView(discord.ui.View):
    """View with dropdown and pagination for voter selection."""

    def __init__(self, poll_name: str, votes: dict, current_page: int = 0):
        super().__init__(timeout=300)
        self.poll_name = poll_name
        self.all_votes = votes
        self.current_page = current_page
        self.voters_per_page = 25

        self._rebuild_components()

    def get_total_pages(self) -> int:
        return max(1, (len(self.all_votes) - 1) // self.voters_per_page + 1)

    def get_page_voters(self) -> dict:
        """Get voters for current page."""
        voters_list = list(self.all_votes.items())
        start_idx = self.current_page * self.voters_per_page
        end_idx = min(start_idx + self.voters_per_page, len(self.all_votes))
        return dict(voters_list[start_idx:end_idx])

    def _rebuild_components(self):
        self.clear_items()

        page_voters = self.get_page_voters()

        # Add dropdown with current page voters
        self.add_item(VoterSelectDropdown(page_voters, self.current_page * self.voters_per_page))

        # Add pagination buttons if needed
        total_pages = self.get_total_pages()
        if total_pages > 1:
            if self.current_page > 0:
                self.add_item(VoterListPrevButton())
            if self.current_page < total_pages - 1:
                self.add_item(VoterListNextButton())

    def get_embed(self) -> discord.Embed:
        total_pages = self.get_total_pages()
        start_idx = self.current_page * self.voters_per_page
        end_idx = min(start_idx + self.voters_per_page, len(self.all_votes))

        embed = discord.Embed(
            title=f"👥 Voters for: {self.poll_name}",
            description=f"**Total Voters:** {len(self.all_votes)}\n"
                        f"**Page {self.current_page + 1} of {total_pages}**\n\n"
                        "Select a voter from the dropdown below to see their votes.",
            color=discord.Color.blue()
        )

        # Show voter names in a compact list
        page_voters = self.get_page_voters()
        voter_names = []
        for i, user in enumerate(page_voters.keys(), start=start_idx + 1):
            voter_names.append(f"{i}. `{user}`")

        # Split into columns for better readability
        mid_point = len(voter_names) // 2 + len(voter_names) % 2

        if len(voter_names) > 12:
            # Split into 2 columns
            col1 = voter_names[:mid_point]
            col2 = voter_names[mid_point:]

            embed.add_field(
                name=f"Voters {start_idx + 1}-{start_idx + mid_point}",
                value="\n".join(col1),
                inline=True
            )
            embed.add_field(
                name=f"Voters {start_idx + mid_point + 1}-{end_idx}",
                value="\n".join(col2) if col2 else "---",
                inline=True
            )
        else:
            # Single column for smaller lists
            embed.add_field(
                name=f"Voters {start_idx + 1}-{end_idx}",
                value="\n".join(voter_names),
                inline=False
            )

        embed.set_footer(text=f"Poll: {self.poll_name} • Showing {start_idx + 1}-{end_idx} of {len(self.all_votes)}")

        return embed


class VoterSelectDropdown(discord.ui.Select):
    """Dropdown to select a voter and see their votes."""

    def __init__(self, page_voters: dict, start_index: int):
        self.page_voters = page_voters
        self.start_index = start_index

        # Create options from page voters (max 25)
        options = []
        for i, (voter, vote_data) in enumerate(page_voters.items()):
            maps_voted = vote_data.get("maps", [])
            # Truncate voter name if too long (max 100 chars)
            display_name = voter[:97] + "..." if len(voter) > 100 else voter

            # Truncate voter name for value (max 100 chars for value too)
            value_name = voter[:97] + "..." if len(voter) > 100 else voter

            options.append(
                discord.SelectOption(
                    label=display_name,
                    value=value_name,  # ← Use voter name instead of index
                    description=f"Voted for {len(maps_voted)} maps"
                )
            )

        super().__init__(
            placeholder="Select a voter to view their votes...",
            options=options,
            custom_id="voter_select_dropdown",
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        voter_name = self.values[0]  # ← Directly use the voter name
        vote_data = self.page_voters.get(voter_name)

        # Safety check in case voter not found
        if not vote_data:
            await interaction.response.send_message(
                f"❌ Could not find voter data for: {voter_name}",
                ephemeral=True
            )
            return

        maps_voted = vote_data.get("maps", [])

        # Build maps list
        if len(maps_voted) <= 20:
            maps_list = "\n".join([f"• **{m}**" for m in maps_voted])
        else:
            # Split into columns if too many maps
            mid = len(maps_voted) // 2
            col1_maps = maps_voted[:mid]
            col2_maps = maps_voted[mid:]
            maps_list = "**Column 1:**\n" + "\n".join([f"• {m}" for m in col1_maps])
            maps_list += "\n\n**Column 2:**\n" + "\n".join([f"• {m}" for m in col2_maps])

        # Format timestamp
        voted_at = vote_data.get("voted_at", "Unknown")
        if voted_at != "Unknown":
            try:
                dt = datetime.fromisoformat(voted_at)
                time_str = dt.strftime("%b %d at %I:%M %p")
            except:
                time_str = "Unknown"
        else:
            time_str = "Unknown"

        embed = discord.Embed(
            title=f"🗳️ Vote Details",
            description=f"**Voter:** `{voter_name}`\n"
                        f"**Maps Selected:** {len(maps_voted)}\n"
                        f"**Voted At:** {time_str}",
            color=discord.Color.green()
        )

        embed.add_field(
            name="Their Votes:",
            value=maps_list,
            inline=False
        )

        await interaction.response.send_message(embed=embed, ephemeral=True)


class VoterListPrevButton(discord.ui.Button):
    """Previous page button for voter list."""

    def __init__(self):
        super().__init__(label="◀ Previous Page", style=discord.ButtonStyle.secondary, custom_id="voter_list_prev", row=1)

    async def callback(self, interaction: discord.Interaction):
        view: VoterDetailView = self.view
        if view.current_page > 0:
            view.current_page -= 1
            view._rebuild_components()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class VoterListNextButton(discord.ui.Button):
    """Next page button for voter list."""

    def __init__(self):
        super().__init__(label="Next Page ▶", style=discord.ButtonStyle.secondary, custom_id="voter_list_next", row=1)

    async def callback(self, interaction: discord.Interaction):
        view: VoterDetailView = self.view
        if view.current_page < view.get_total_pages() - 1:
            view.current_page += 1
            view._rebuild_components()
            await interaction.response.edit_message(embed=view.get_embed(), view=view)


class ShowVotersButton(discord.ui.Button):
    """Button to show voter list with dropdown selection - PERSISTENT."""

    def __init__(self, poll_name: str):  # ← NEW: only takes poll_name
        super().__init__(
            label=f"👥 View Voters",  # ← No count (we don't have votes here)
            style=discord.ButtonStyle.primary,
            custom_id=f"show_voters:{poll_name}"  # ← IMPORTANT: Makes it persistent
        )
        self.poll_name = poll_name

    async def callback(self, interaction: discord.Interaction):
        # Reload votes from file (state lost on restart)
        all_votes = await load_votes()

        if self.poll_name not in all_votes:
            await interaction.response.send_message(
                f"❌ Poll '**{self.poll_name}**' not found!",
                ephemeral=True
            )
            return

        votes = all_votes[self.poll_name]["votes"]

        if not votes:
            await interaction.response.send_message(
                "❌ No one has voted yet!",
                ephemeral=True
            )
            return

        # Create voter detail view
        view = VoterDetailView(self.poll_name, votes, current_page=0)

        await interaction.response.send_message(
            embed=view.get_embed(),
            view=view,
            ephemeral=True
        )

class VoteResultsView(discord.ui.View):
    """View with button to show voter details."""

    def __init__(self, poll_name: str):
        super().__init__(timeout=None)
        self.poll_name = poll_name
        self.add_item(ShowVotersButton(poll_name))

# ============================================================
# INIT / COMMAND REGISTRATION
# ============================================================

bot: commands.Bot | None = None


def init_maps_module(bot_ref: commands.Bot) -> None:
    global bot
    bot = bot_ref

    @bot.tree.command(name="map", description="Manage maps (add, edit, delete, view, bulk import)", guilds=GUILD_OBJS)
    async def map_command(interaction: discord.Interaction) -> None:
        maps = await load_maps()
        view = MapActionView(maps, interaction)
        await interaction.response.send_message("Choose a map action", view=view, ephemeral=True)

    @bot.tree.command(
        name="searchmap",
        description="Search for a map by name or size",
        guilds=GUILD_OBJS,
    )
    async def search_map(interaction: discord.Interaction, query: str) -> None:
        await handle_search_map(interaction, query)

    @bot.tree.command(
        name="mappool",
        description="Manage tournament map pools",
        guilds=GUILD_OBJS,
    )
    async def mappool(
        interaction: discord.Interaction,
    ) -> None:
        view = MapPoolActionView(interaction)
        await interaction.response.send_message(
            "Choose an action for map pool:",
            view=view,
            ephemeral=True,
        )

    @bot.tree.command(
        name="mapweeks",
        description="Manage map weeks for tournaments",
        guilds=GUILD_OBJS,
    )
    @is_admin_or_manager_decorator()
    async def mapweeks(
        interaction: discord.Interaction,
    ) -> None:
        tournaments = await load_tournaments()
        if not tournaments:
            await interaction.response.send_message(
                "No tournaments found.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "Select a tournament:",
            view=MapWeeksDropdownView(tournaments, interaction.user.id),
            ephemeral=True,
        )

    @bot.tree.command(
        name="graphics",
        description="Manage map-week graphics",
        guilds=GUILD_OBJS,
    )
    @is_admin_or_manager_decorator()
    async def graphics(
        interaction: discord.Interaction,
    ) -> None:
        map_weeks = await load_map_weeks()
        tournaments = [e.get("tournament") for e in map_weeks]
        if not tournaments:
            await interaction.response.send_message(
                "No tournaments with mapweeks found.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "Select a tournament:",
            view=GraphicsTournamentDropdownView(tournaments, interaction.user.id),
            ephemeral=True,
        )

    bot_logger.info("✅ Maps module initialized: /map, /searchmap, /mappool, /mapweeks, /graphics registered")
