import discord
from discord import ui, Interaction, app_commands
from discord.ui import Select, Button, View
import json
import os
import shutil
from typing import Dict, List, Optional
from utils import bot_logger
from config import GUILD_OBJS

# ========================================
# COMMAND PERMISSIONS DATA STRUCTURE
# ========================================

COMMAND_PERMISSIONS_FILE = "data/command_permissions.json"


class CommandPermissionsManager:
    """Manages which commands are enabled/disabled - PER-SERVER WITH ROLE SUPPORT"""

    def __init__(self):
        self._data = {
            "guilds": {},  # {guild_id: {"name": str, "permissions": {}}}
            "global": {}  # Global defaults for all servers
        }
        self._load_permissions()

    def _load_permissions(self):
        """Load permissions from file with auto-migration"""
        try:
            if os.path.exists(COMMAND_PERMISSIONS_FILE):
                with open(COMMAND_PERMISSIONS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                # Check if old format (needs migration)
                if "guilds" not in data and "global" not in data:
                    bot_logger.info("Detected old permission format, migrating...")
                    self._migrate_old_format(data)
                else:
                    self._data = data
                    bot_logger.info(f"Loaded permissions for {len(self._data['guilds'])} servers")
            else:
                bot_logger.info("No command permissions file found, starting fresh")
        except Exception as e:
            bot_logger.error(f"Error loading command permissions: {e}")
            self._data = {"guilds": {}, "global": {}}

    def _migrate_old_format(self, old_data: dict):
        """Migrate from global format to per-server format"""
        try:
            # Create backup
            backup_file = COMMAND_PERMISSIONS_FILE + ".backup"
            shutil.copy2(COMMAND_PERMISSIONS_FILE, backup_file)
            bot_logger.info(f"Created backup at {backup_file}")

            # If we have guild objects, assign old data to first guild
            if GUILD_OBJS:
                first_guild = GUILD_OBJS[0]
                guild_id = getattr(first_guild, 'id', first_guild)
                guild_name = getattr(first_guild, 'name', f'Guild {guild_id}')
                self._data["guilds"][str(guild_id)] = {
                    "name": guild_name,
                    "permissions": old_data
                }
                bot_logger.info(f"Migrated old permissions to guild: {guild_name}")
            else:
                # No guilds yet, store in global
                self._data["global"] = old_data
                bot_logger.info("Migrated old permissions to global defaults")

            self._save_permissions()
            bot_logger.info("Migration completed successfully!")
        except Exception as e:
            bot_logger.error(f"Error during migration: {e}")
            self._data = {"guilds": {}, "global": old_data}

    def _save_permissions(self):
        """Save permissions to file"""
        try:
            os.makedirs(os.path.dirname(COMMAND_PERMISSIONS_FILE), exist_ok=True)
            with open(COMMAND_PERMISSIONS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=4)
            bot_logger.info(f"Saved permissions for {len(self._data['guilds'])} servers")
        except Exception as e:
            bot_logger.error(f"Error saving command permissions: {e}")

    def is_command_enabled(self, command_name: str, guild_id: int = None, user_roles: List[int] = None) -> bool:
        """
        Check if command is enabled for a user

        Args:
            command_name: Command to check
            guild_id: Which server
            user_roles: List of role IDs the user has (None = check only enabled status)
        """
        # Get permission config
        perm_config = self._get_permission_config(command_name, guild_id)

        if not perm_config:
            return True  # No restrictions = enabled for everyone

        # If disabled, return False
        if not perm_config.get("enabled", True):
            return False

        # If no role check needed (user_roles not provided), just return enabled status
        if user_roles is None:
            return True

        # Check role restrictions
        allowed_roles = perm_config.get("allowed_roles", [])

        # Empty list means everyone (when enabled)
        if not allowed_roles:
            return True

        # Check if user has any of the allowed roles
        return any(role_id in allowed_roles for role_id in user_roles)

    def set_command_enabled(self, command_name: str, enabled: bool, reason: str = "", guild_id: int = None,
                            allowed_roles: List[int] = None):
        """
        Enable or disable a command with optional role restrictions

        Args:
            command_name: Command to modify
            enabled: True = visible, False = hidden
            reason: Why this change was made
            guild_id: Which server (None = global)
            allowed_roles: List of role IDs that can see this command (None = everyone, [] = admin only)
        """
        if guild_id:
            # Set for specific guild
            guild_str = str(guild_id)
            if guild_str not in self._data["guilds"]:
                guild_obj = discord.utils.get(GUILD_OBJS, id=guild_id)
                self._data["guilds"][guild_str] = {
                    "name": getattr(guild_obj, 'name', f"Guild {guild_id}") if guild_obj else f"Guild {guild_id}",
                    "permissions": {}
                }

            self._data["guilds"][guild_str]["permissions"][command_name] = {
                "enabled": enabled,
                "reason": reason,
                "allowed_roles": allowed_roles if allowed_roles is not None else [],
                "mode": self._get_permission_mode(enabled, allowed_roles)
            }

            location = f"guild {self._data['guilds'][guild_str]['name']}"
        else:
            # Set globally
            self._data["global"][command_name] = {
                "enabled": enabled,
                "reason": reason,
                "allowed_roles": allowed_roles if allowed_roles is not None else [],
                "mode": self._get_permission_mode(enabled, allowed_roles)
            }
            location = "globally"

        self._save_permissions()
        bot_logger.info(
            f"Command '{command_name}' set to mode '{self._get_permission_mode(enabled, allowed_roles)}' {location}: {reason}")

    def _get_permission_mode(self, enabled: bool, allowed_roles: List[int] = None) -> str:
        """Determine permission mode from settings"""
        if not enabled:
            return "admin_only"
        elif allowed_roles is None or len(allowed_roles) == 0:
            return "everyone"
        else:
            return "role_restricted"

    def _get_permission_config(self, command_name: str, guild_id: int = None) -> dict:
        """Get permission configuration for a command"""
        # Check guild-specific first
        if guild_id:
            guild_str = str(guild_id)
            if guild_str in self._data["guilds"]:
                guild_perms = self._data["guilds"][guild_str].get("permissions", {})
                if command_name in guild_perms:
                    return guild_perms[command_name]

        # Fall back to global defaults
        if command_name in self._data["global"]:
            return self._data["global"][command_name]

        return {}

    def get_disabled_reason(self, command_name: str, guild_id: int = None) -> str:
        """Get reason why command is disabled"""
        config = self._get_permission_config(command_name, guild_id)
        return config.get("reason", "")

    def get_allowed_roles(self, command_name: str, guild_id: int = None) -> List[int]:
        """Get list of role IDs allowed to use this command"""
        config = self._get_permission_config(command_name, guild_id)
        return config.get("allowed_roles", [])

    def get_permission_mode(self, command_name: str, guild_id: int = None) -> str:
        """Get permission mode: 'everyone', 'role_restricted', or 'admin_only'"""
        config = self._get_permission_config(command_name, guild_id)
        return config.get("mode", "everyone")

    def get_guild_permissions(self, guild_id: int) -> Dict[str, dict]:
        """Get all permissions for a specific guild"""
        guild_str = str(guild_id)
        if guild_str in self._data["guilds"]:
            return self._data["guilds"][guild_str].get("permissions", {}).copy()
        return {}

    def copy_permissions(self, source_guild_id: int, target_guild_id: int):
        """Copy permissions from one guild to another"""
        source_str = str(source_guild_id)
        target_str = str(target_guild_id)

        if source_str not in self._data["guilds"]:
            return False

        # Get target guild name
        target_guild = discord.utils.get(GUILD_OBJS, id=target_guild_id)
        target_name = getattr(target_guild, 'name',
                              f"Guild {target_guild_id}") if target_guild else f"Guild {target_guild_id}"

        # Copy permissions
        source_perms = self._data["guilds"][source_str].get("permissions", {})
        self._data["guilds"][target_str] = {
            "name": target_name,
            "permissions": source_perms.copy()
        }

        self._save_permissions()
        bot_logger.info(f"Copied permissions from {source_str} to {target_str}")
        return True

    def reset_guild(self, guild_id: int):
        """Reset a guild to defaults (remove all custom permissions)"""
        guild_str = str(guild_id)
        if guild_str in self._data["guilds"]:
            del self._data["guilds"][guild_str]
            self._save_permissions()
            bot_logger.info(f"Reset permissions for guild {guild_id}")
            return True
        return False

    def get_all_guilds(self) -> List[tuple]:
        """Get list of all guilds with permissions (guild_id, guild_name)"""
        result = []
        for guild_id_str, data in self._data["guilds"].items():
            result.append((int(guild_id_str), data.get("name", f"Guild {guild_id_str}")))
        return result

    def get_disabled_commands(self, guild_id: int = None) -> List[str]:
        """Get list of disabled command names for a guild"""
        disabled = []

        # Check guild-specific
        if guild_id:
            guild_perms = self.get_guild_permissions(guild_id)
            for cmd, data in guild_perms.items():
                if not data.get("enabled", True):
                    disabled.append(cmd)

        # Add global disabled commands
        for cmd, data in self._data["global"].items():
            if not data.get("enabled", True) and cmd not in disabled:
                disabled.append(cmd)

        return disabled


# Global instance
command_permissions = CommandPermissionsManager()


# ========================================
# DROPDOWN/SUBCOMMAND PERMISSION CHECKER
# ========================================

async def check_dropdown_enabled(interaction, command_name: str, dropdown_name: str = None) -> bool:
    """
    Check if a dropdown/select within a command is enabled - GUILD-AWARE VERSION

    Args:
        interaction: Discord interaction
        command_name: Parent command name (e.g., "matches", "validatelineup")
        dropdown_name: Specific dropdown/action (e.g., "schedule", "edit", "delete")

    Returns:
        True if allowed, False if blocked
    """
    # Admins bypass all restrictions
    if interaction.user.guild_permissions.administrator:
        return True

    guild_id = interaction.guild.id if interaction.guild else None

    # Check parent command first
    if not command_permissions.is_command_enabled(command_name, guild_id):
        reason = command_permissions.get_disabled_reason(command_name, guild_id)
        await interaction.response.send_message(
            f"🚫 **Command Disabled**\n"
            f"The `/{command_name}` command is currently disabled in this server.\n"
            f"**Reason:** {reason if reason else 'No reason provided'}",
            ephemeral=True
        )
        return False

    # Check specific dropdown action if provided
    if dropdown_name:
        full_key = f"{command_name}.{dropdown_name}"
        if not command_permissions.is_command_enabled(full_key, guild_id):
            reason = command_permissions.get_disabled_reason(full_key, guild_id)
            await interaction.response.send_message(
                f"🚫 **Action Disabled**\n"
                f"The **{dropdown_name}** action in `/{command_name}` is currently disabled in this server.\n"
                f"**Reason:** {reason if reason else 'No reason provided'}",
                ephemeral=True
            )
            return False

    return True


# ========================================
# COMMAND VISIBILITY CONTROL
# ========================================

async def sync_command_permissions(bot):
    """
    Sync command tree with current permissions.
    This updates which commands are visible to users.
    GUILD-SPECIFIC VERSION - FIXED
    """
    try:
        synced_count = 0
        for guild in GUILD_OBJS:
            # Safe access to guild attributes - FIXED
            guild_id = getattr(guild, 'id', guild)
            guild_name = getattr(guild, 'name', f'Guild {guild_id}')

            disabled_commands = command_permissions.get_disabled_commands(guild_id)
            guild_commands = bot.tree.get_commands(guild=guild)

            # Update default_permissions for each command
            for cmd in guild_commands:
                if cmd.name in disabled_commands:
                    # Set to admin-only (requires administrator permission)
                    cmd.default_permissions = discord.Permissions(administrator=True)
                else:
                    # Set to default (everyone can see)
                    cmd.default_permissions = discord.Permissions(send_messages=True)
                synced_count += 1

            # Sync the tree to Discord for this guild
            await bot.tree.sync(guild=guild)
            bot_logger.info(f"Command permissions synced for guild: {guild_name}")

        bot_logger.info(f"Successfully synced {synced_count} commands across {len(GUILD_OBJS)} guilds")
        return True
    except Exception as e:
        bot_logger.error(f"Error syncing command permissions: {e}", exc_info=True)
        return False


# ========================================
# DISCORD UI FOR COMMAND MANAGEMENT
# ========================================

class CommandCategorySelect(Select):
    """Select menu to choose command category"""

    def __init__(self, all_commands: Dict[str, List[str]], bot, guild_id: int):
        self.all_commands = all_commands
        self.bot = bot
        self.guild_id = guild_id

        options = [
            discord.SelectOption(
                label=category,
                description=f"{len(commands)} commands",
                emoji="📁"
            )
            for category, commands in all_commands.items()
        ]

        super().__init__(
            placeholder="Select a command category...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="category_select"
        )

    async def callback(self, interaction: Interaction):
        category = self.values[0]
        commands = self.all_commands[category]

        # Show category action menu (view, hide all, show all)
        view = View(timeout=120)
        view.add_item(CategoryActionSelect(category, commands, self.bot, self.guild_id))

        # Count stats for this category
        disabled_count = len([
            cmd for cmd in commands
            if not command_permissions.is_command_enabled(cmd, self.guild_id)
        ])

        embed = discord.Embed(
            title=f"📁 Category: {category}",
            description=(
                f"**Total Commands:** {len(commands)}\n"
                f"**✅ Visible:** {len(commands) - disabled_count}\n"
                f"**🔒 Hidden:** {disabled_count}\n\n"
                "Choose an action below:"
            ),
            color=discord.Color.blue()
        )

        # Add back button
        back_btn = Button(label="⬅ Back to Categories", style=discord.ButtonStyle.secondary, row=1)

        async def back_callback(inter: Interaction):
            all_commands = get_all_commands(self.bot)
            main_view = CommandManagerView(all_commands, self.bot, self.guild_id, inter.guild.name)
            main_embed = main_view.create_embed()
            await inter.response.edit_message(embed=main_embed, view=main_view)

        back_btn.callback = back_callback
        view.add_item(back_btn)

        await interaction.response.edit_message(embed=embed, view=view)


class CategoryActionSelect(Select):
    """Action selector for category management"""

    def __init__(self, category: str, commands: List[str], bot, guild_id: int):
        self.category = category
        self.commands = commands
        self.bot = bot
        self.guild_id = guild_id

        # Count enabled/disabled in category
        disabled_count = len([
            cmd for cmd in commands
            if not command_permissions.is_command_enabled(cmd, guild_id)
        ])

        options = [
            discord.SelectOption(
                label="View Commands",
                value="view",
                emoji="👁️",
                description="See individual commands in this category"
            ),
            discord.SelectOption(
                label="Hide Entire Category",
                value="hide_all",
                emoji="🔒",
                description=f"Hide all {len(commands)} commands"
            ),
            discord.SelectOption(
                label="Show Entire Category",
                value="show_all",
                emoji="✅",
                description=f"Make all {len(commands)} commands visible"
            ),
        ]

        super().__init__(
            placeholder="Choose an action for this category...",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction: Interaction):
        action = self.values[0]

        if action == "view":
            # Show command list for this category
            view = CommandListView(self.category, self.commands, self.bot, self.guild_id)
            embed = view.create_embed()
            await interaction.response.edit_message(embed=embed, view=view)

        elif action == "hide_all":
            # Show confirmation
            view = CategoryBulkActionView(
                self.category,
                self.commands,
                self.bot,
                self.guild_id,
                enabled=False
            )

            embed = discord.Embed(
                title=f"⚠️ Hide Category: {self.category}",
                description=(
                        f"Are you sure you want to **HIDE** all {len(self.commands)} commands in this category?\n\n"
                        "**Commands that will be hidden:**\n" +
                        "\n".join([f"• `/{cmd}`" for cmd in self.commands[:10]]) +
                        (f"\n... and {len(self.commands) - 10} more" if len(self.commands) > 10 else "")
                ),
                color=discord.Color.red()
            )

            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

        elif action == "show_all":
            # Show confirmation
            view = CategoryBulkActionView(
                self.category,
                self.commands,
                self.bot,
                self.guild_id,
                enabled=True
            )

            embed = discord.Embed(
                title=f"✅ Show Category: {self.category}",
                description=(
                        f"Are you sure you want to **SHOW** all {len(self.commands)} commands in this category?\n\n"
                        "**Commands that will be made visible:**\n" +
                        "\n".join([f"• `/{cmd}`" for cmd in self.commands[:10]]) +
                        (f"\n... and {len(self.commands) - 10} more" if len(self.commands) > 10 else "")
                ),
                color=discord.Color.green()
            )

            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class CategoryBulkActionView(View):
    """Confirmation view for bulk category actions"""

    def __init__(self, category: str, commands: List[str], bot, guild_id: int, enabled: bool):
        super().__init__(timeout=60)
        self.category = category
        self.commands = commands
        self.bot = bot
        self.guild_id = guild_id
        self.enabled = enabled

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.danger, row=0)
    async def confirm_action(self, interaction: Interaction, button: Button):
        """Perform bulk action"""
        await interaction.response.defer(ephemeral=False)

        reason = f"Category {'enabled' if self.enabled else 'disabled'} by admin"

        # Apply to all commands in category
        for cmd in self.commands:
            command_permissions.set_command_enabled(cmd, self.enabled, reason, self.guild_id)

        # Sync with Discord
        await sync_command_permissions(self.bot)

        action_text = "✅ Made Visible" if self.enabled else "🔒 Hidden"
        embed = discord.Embed(
            title=f"{action_text}: {self.category}",
            description=f"Successfully updated {len(self.commands)} commands in this category.",
            color=discord.Color.green() if self.enabled else discord.Color.red()
        )

        await interaction.followup.send(embed=embed, ephemeral=False)

        # Return to category selection
        all_commands = get_all_commands(self.bot)
        view = CommandManagerView(all_commands, self.bot, self.guild_id, interaction.guild.name)
        embed = view.create_embed()
        await interaction.edit_original_response(embed=embed, view=view)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.secondary, row=0)
    async def cancel_action(self, interaction: Interaction, button: Button):
        """Cancel bulk action"""
        # Return to main view
        all_commands = get_all_commands(self.bot)
        view = CommandManagerView(all_commands, self.bot, self.guild_id, interaction.guild.name)
        embed = view.create_embed()
        await interaction.response.edit_message(embed=embed, view=view)


class CommandListView(View):
    """View showing commands in a category with enable/disable buttons"""

    def __init__(self, category: str, commands: List[str], bot, guild_id: int):
        super().__init__(timeout=300)
        self.category = category
        self.commands = commands
        self.bot = bot
        self.guild_id = guild_id
        self.current_page = 0
        self.commands_per_page = 10
        self.update_buttons()

    def create_embed(self) -> discord.Embed:
        """Create embed showing commands WITH SUBCOMMANDS"""
        start_idx = self.current_page * self.commands_per_page
        end_idx = start_idx + self.commands_per_page
        page_commands = self.commands[start_idx:end_idx]

        embed = discord.Embed(
            title=f"📋 Commands: {self.category}",
            description=f"Page {self.current_page + 1}/{self.total_pages}\n**🔒 Disabled commands are HIDDEN from users**",
            color=discord.Color.blue()
        )

        for cmd in page_commands:
            enabled = command_permissions.is_command_enabled(cmd, self.guild_id)
            status = "✅ Visible to All" if enabled else "🔒 Hidden (Admin Only)"
            reason = command_permissions.get_disabled_reason(cmd, self.guild_id) if not enabled else ""

            # Format subcommands with indentation
            if '.' in cmd:
                parent, action = cmd.split('.', 1)
                display_name = f"  ↳ `/{parent}` → **{action}**"
            else:
                display_name = f"`/{cmd}`"

            embed.add_field(
                name=f"{display_name} - {status}",
                value=reason if reason else "No restrictions",
                inline=False
            )

        embed.set_footer(text=f"Total commands in {self.category}: {len(self.commands)}")
        return embed

    @property
    def total_pages(self) -> int:
        return (len(self.commands) + self.commands_per_page - 1) // self.commands_per_page

    def update_buttons(self):
        """Update navigation and action buttons"""
        self.clear_items()

        # Command selector
        options = []
        start_idx = self.current_page * self.commands_per_page
        end_idx = start_idx + self.commands_per_page
        page_commands = self.commands[start_idx:end_idx]

        for cmd in page_commands:
            enabled = command_permissions.is_command_enabled(cmd, self.guild_id)

            # Format label for subcommands
            if '.' in cmd:
                parent, action = cmd.split('.', 1)
                label = f"  ↳ {parent} → {action}"
            else:
                label = cmd

            options.append(
                discord.SelectOption(
                    label=label,
                    value=cmd,
                    description="Visible to all" if enabled else "Hidden (admin only)",
                    emoji="✅" if enabled else "🔒"
                )
            )

        if options:
            select = Select(
                placeholder="Select a command to manage...",
                options=options,
                custom_id="command_select"
            )
            select.callback = self.command_selected
            self.add_item(select)

        # Navigation buttons
        if self.total_pages > 1:
            prev_btn = Button(label="◀ Previous", style=discord.ButtonStyle.secondary, disabled=self.current_page == 0,
                              row=1)
            prev_btn.callback = self.prev_page
            self.add_item(prev_btn)

            page_btn = Button(label=f"Page {self.current_page + 1}/{self.total_pages}",
                              style=discord.ButtonStyle.secondary, disabled=True, row=1)
            self.add_item(page_btn)

            next_btn = Button(label="Next ▶", style=discord.ButtonStyle.secondary,
                              disabled=self.current_page >= self.total_pages - 1, row=1)
            next_btn.callback = self.next_page
            self.add_item(next_btn)

        # Action buttons - UPDATED
        back_btn = Button(label="⬅ Back to Category Menu", style=discord.ButtonStyle.primary, row=2)
        back_btn.callback = self.back_to_category_menu
        self.add_item(back_btn)

        refresh_btn = Button(label="🔄 Refresh", style=discord.ButtonStyle.secondary, row=2)
        refresh_btn.callback = self.refresh
        self.add_item(refresh_btn)

    async def command_selected(self, interaction: Interaction):
        """Handle command selection"""
        command_name = interaction.data["values"][0]
        modal = CommandManageModal(command_name, self.bot, self.guild_id)
        await interaction.response.send_modal(modal)

    async def prev_page(self, interaction: Interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.update_buttons()
            embed = self.create_embed()
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.defer()

    async def next_page(self, interaction: Interaction):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.update_buttons()
            embed = self.create_embed()
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.defer()

    async def back_to_category_menu(self, interaction: Interaction):
        """Go back to category action menu (View/Hide All/Show All)"""
        # Create category action view
        view = View(timeout=120)
        view.add_item(CategoryActionSelect(self.category, self.commands, self.bot, self.guild_id))

        # Count stats for this category
        disabled_count = len([
            cmd for cmd in self.commands
            if not command_permissions.is_command_enabled(cmd, self.guild_id)
        ])

        embed = discord.Embed(
            title=f"📁 Category: {self.category}",
            description=(
                f"**Total Commands:** {len(self.commands)}\n"
                f"**✅ Visible:** {len(self.commands) - disabled_count}\n"
                f"**🔒 Hidden:** {disabled_count}\n\n"
                "Choose an action below:"
            ),
            color=discord.Color.blue()
        )

        # Add back to categories button
        back_btn = Button(label="⬅ Back to All Categories", style=discord.ButtonStyle.secondary, row=1)

        async def back_to_all_callback(inter: Interaction):
            all_commands = get_all_commands(self.bot)
            main_view = CommandManagerView(all_commands, self.bot, self.guild_id, inter.guild.name)
            main_embed = main_view.create_embed()
            await inter.response.edit_message(embed=main_embed, view=main_view)

        back_btn.callback = back_to_all_callback
        view.add_item(back_btn)

        await interaction.response.edit_message(embed=embed, view=view)

    async def refresh(self, interaction: Interaction):
        self.update_buttons()
        embed = self.create_embed()
        await interaction.response.edit_message(embed=embed, view=self)


class CommandManageModal(discord.ui.Modal, title="Manage Command"):
    """Modal for enabling/disabling a command"""

    def __init__(self, command_name: str, bot, guild_id: int):
        super().__init__()
        self.command_name = command_name
        self.bot = bot
        self.guild_id = guild_id

        current_enabled = command_permissions.is_command_enabled(command_name, guild_id)
        current_reason = command_permissions.get_disabled_reason(command_name, guild_id)

        self.action = discord.ui.TextInput(
            label="Action (enable/disable)",
            placeholder="Type 'enable' or 'disable'",
            default="enable" if current_enabled else "disable",
            max_length=10
        )

        self.reason = discord.ui.TextInput(
            label="Reason (for disable)",
            placeholder="Why is this command being disabled?",
            style=discord.TextStyle.paragraph,
            default=current_reason,
            required=False,
            max_length=200
        )

        self.add_item(self.action)
        self.add_item(self.reason)

    async def on_submit(self, interaction: Interaction):
        action = self.action.value.strip().lower()
        reason = self.reason.value.strip()

        if action not in ["enable", "disable"]:
            await interaction.response.send_message(
                "❌ Invalid action. Use 'enable' or 'disable'.",
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=False)

        enabled = (action == "enable")
        command_permissions.set_command_enabled(self.command_name, enabled, reason, self.guild_id)

        # Sync commands with Discord
        sync_success = await sync_command_permissions(self.bot)

        if sync_success:
            status = "✅ Enabled & Visible" if enabled else "🔒 Disabled & Hidden"
            embed = discord.Embed(
                title=f"{status}",
                description=f"Command: `/{self.command_name}`\nServer: {interaction.guild.name}",
                color=discord.Color.green() if enabled else discord.Color.red()
            )

            if not enabled and reason:
                embed.add_field(name="Reason", value=reason, inline=False)

            embed.set_footer(text="Changes applied immediately! Users may need to refresh Discord.")
            await interaction.followup.send(embed=embed, ephemeral=False)
        else:
            await interaction.followup.send(
                "⚠️ Command status updated, but sync failed. Restart bot to apply changes.",
                ephemeral=True
            )


class CopyFromServerSelect(Select):
    """Select menu to copy permissions from another server"""

    def __init__(self, target_guild_id: int, bot):
        self.target_guild_id = target_guild_id
        self.bot = bot

        # Get all guilds with permissions
        all_guilds = command_permissions.get_all_guilds()

        options = []
        for guild_id, guild_name in all_guilds:
            if guild_id != target_guild_id:  # Don't include current server
                options.append(
                    discord.SelectOption(
                        label=guild_name,
                        description=f"Copy settings from {guild_name}",
                        value=str(guild_id),
                        emoji="📋"
                    )
                )

        if not options:
            options.append(
                discord.SelectOption(
                    label="No other servers found",
                    description="Configure other servers first",
                    value="none"
                )
            )

        super().__init__(
            placeholder="Select a server to copy from...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: Interaction):
        source_guild_id = self.values[0]

        if source_guild_id == "none":
            await interaction.response.send_message("❌ No other servers to copy from.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=False)

        success = command_permissions.copy_permissions(int(source_guild_id), self.target_guild_id)

        if success:
            await sync_command_permissions(self.bot)

            source_name = next((name for gid, name in command_permissions.get_all_guilds() if gid == int(source_guild_id)), "Unknown")

            embed = discord.Embed(
                title="✅ Settings Copied",
                description=f"Copied all permission settings from **{source_name}** to this server.",
                color=discord.Color.green()
            )
            embed.set_footer(text="You can now customize these settings for this server.")
            await interaction.followup.send(embed=embed, ephemeral=False)
        else:
            await interaction.followup.send("❌ Failed to copy settings.", ephemeral=True)


class CommandManagerView(View):
    """Main view for command management"""

    def __init__(self, all_commands: Dict[str, List[str]], bot, guild_id: int, guild_name: str = None):
        super().__init__(timeout=300)
        self.all_commands = all_commands
        self.bot = bot
        self.guild_id = guild_id
        self.guild_name = guild_name or f"Guild {guild_id}"

        # Add category selector
        self.add_item(CommandCategorySelect(all_commands, bot, guild_id))

        # Add action buttons
        copy_btn = Button(label="Copy from Server", style=discord.ButtonStyle.primary, row=1)
        copy_btn.callback = self.copy_from_server
        self.add_item(copy_btn)

        reset_btn = Button(label="Reset to Defaults", style=discord.ButtonStyle.danger, row=1)
        reset_btn.callback = self.reset_server
        self.add_item(reset_btn)

        stats_btn = Button(label="View Hidden Commands", style=discord.ButtonStyle.secondary, row=1)
        stats_btn.callback = self.show_stats
        self.add_item(stats_btn)

    def create_embed(self) -> discord.Embed:
        """Create main embed - WITH REAL SERVER NAME"""
        guild_name = self.guild_name

        total_commands = sum(len(cmds) for cmds in self.all_commands.values())
        disabled_count = len([
            cmd for cmds in self.all_commands.values()
            for cmd in cmds
            if not command_permissions.is_command_enabled(cmd, self.guild_id)
        ])

        embed = discord.Embed(
            title="🛠️ Command Visibility Manager",
            description=(
                f"**Current Server:** {guild_name}\n"
                f"**Mode:** Per-Server Settings\n\n"
                "Control which commands are visible to users in this server.\n"
                "**Disabled commands are COMPLETELY HIDDEN from non-admins.**\n\n"
                f"**Total Commands:** {total_commands}\n"
                f"**✅ Visible:** {total_commands - disabled_count}\n"
                f"**🔒 Hidden:** {disabled_count}"
            ),
            color=discord.Color.gold()
        )

        for category, commands in self.all_commands.items():
            disabled_in_cat = len([
                cmd for cmd in commands
                if not command_permissions.is_command_enabled(cmd, self.guild_id)
            ])
            status = f"{len(commands)} commands"
            if disabled_in_cat > 0:
                status += f" ({disabled_in_cat} hidden)"

            embed.add_field(name=f"📁 {category}", value=status, inline=True)

        embed.set_footer(text="Select a category to manage commands | Changes apply immediately")
        return embed

    async def copy_from_server(self, interaction: Interaction):
        """Show server selection to copy from"""
        view = View(timeout=60)
        view.add_item(CopyFromServerSelect(self.guild_id, self.bot))

        embed = discord.Embed(
            title="📋 Copy Settings from Another Server",
            description="Select a server to copy all permission settings from.\n\n"
                       "This will **replace** all current settings in this server.",
            color=discord.Color.blue()
        )

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def reset_server(self, interaction: Interaction):
        """Show confirmation before resetting server to defaults"""
        view = ResetConfirmView(self.bot, self.guild_id, self.guild_name)

        embed = discord.Embed(
            title="⚠️ Reset to Defaults - Confirmation Required",
            description=(
                f"**Server:** {self.guild_name}\n\n"
                "Are you sure you want to reset ALL command permissions to defaults?\n\n"
                "**This will:**\n"
                "• Remove all custom enable/disable settings\n"
                "• Make all commands visible to users\n"
                "• Cannot be undone (unless you copy from another server)\n\n"
                "**Click Confirm Reset to proceed or Cancel to go back.**"
            ),
            color=discord.Color.orange()
        )

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def show_stats(self, interaction: Interaction):
        """Show hidden commands statistics"""
        disabled = [
            (cmd, command_permissions.get_disabled_reason(cmd, self.guild_id))
            for cmds in self.all_commands.values()
            for cmd in cmds
            if not command_permissions.is_command_enabled(cmd, self.guild_id)
        ]

        embed = discord.Embed(title="🔒 Hidden Commands", color=discord.Color.red())

        if disabled:
            disabled_list = "\n".join([
                f"`/{cmd}` - {reason if reason else 'No reason'}"
                for cmd, reason in disabled[:15]
            ])
            if len(disabled) > 15:
                disabled_list += f"\n... and {len(disabled) - 15} more"

            embed.add_field(
                name=f"🚫 Currently Hidden ({len(disabled)} total)",
                value=disabled_list,
                inline=False
            )
            embed.set_footer(text="These commands are invisible to regular users in this server")
        else:
            embed.description = "All commands are currently visible! ✅"

        await interaction.response.send_message(embed=embed, ephemeral=True)


class ResetConfirmView(View):
    """Confirmation dialog for resetting server to defaults"""

    def __init__(self, bot, guild_id: int, guild_name: str):
        super().__init__(timeout=60)
        self.bot = bot
        self.guild_id = guild_id
        self.guild_name = guild_name

    @discord.ui.button(label="✅ Confirm Reset", style=discord.ButtonStyle.danger, row=0)
    async def confirm_reset(self, interaction: Interaction, button: Button):
        """Confirm and perform reset"""
        await interaction.response.defer(ephemeral=False)

        # Perform reset
        command_permissions.reset_guild(self.guild_id)
        await sync_command_permissions(self.bot)

        embed = discord.Embed(
            title="🔄 Server Reset Complete",
            description="All custom command restrictions have been removed from this server.\n"
                        "All commands are now visible to users (using global defaults if any).",
            color=discord.Color.green()
        )

        await interaction.followup.send(embed=embed, ephemeral=False)

        # Return to main view
        all_commands = get_all_commands(self.bot)
        view = CommandManagerView(all_commands, self.bot, self.guild_id, self.guild_name)
        embed = view.create_embed()
        await interaction.edit_original_response(embed=embed, view=view)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.secondary, row=0)
    async def cancel_reset(self, interaction: Interaction, button: Button):
        """Cancel reset operation"""
        # Return to main view
        all_commands = get_all_commands(self.bot)
        view = CommandManagerView(all_commands, self.bot, self.guild_id, self.guild_name)
        embed = view.create_embed()
        await interaction.response.edit_message(embed=embed, view=view)


# ========================================
# HELPER FUNCTIONS
# ========================================

def get_all_commands(bot) -> Dict[str, List[str]]:
    """
    Get all bot commands organized by category.
    NOW INCLUDES SUBCOMMANDS (e.g., matches.schedule, map.add)
    """
    commands_by_category = {}

    if GUILD_OBJS:
        guild = GUILD_OBJS[0]
        commands = bot.tree.get_commands(guild=guild)

        for command in commands:
            name = command.name

            # Categorize commands
            if name == 'managecommands':
                category = "⚙️ Admin Tools"
            elif name.startswith(('add', 'create', 'new', 'bulkadd')) and 'team' in name:
                category = "🏆 Team Management"
            elif name.startswith(('delete', 'remove')) and 'team' in name:
                category = "🏆 Team Management"
            elif name.startswith(('list', 'view', 'show', 'team')) and 'team' in name:
                category = "🏆 Team Management"
            elif name.startswith(('edit', 'update', 'modify', 'set')) and 'team' in name:
                category = "🏆 Team Management"
            elif name in ['validatelineup', 'pickships', 'quickvalidate']:
                category = "📋 Lineup Validation"
            elif 'tournament' in name:
                category = "🏅 Tournament Management"
            elif 'map' in name or 'week' in name or 'graphics' in name:
                category = "🗺️ Map Management"
            elif 'match' in name:
                category = "⚔️ Match Management"
            elif 'preset' in name or 'tier' in name or 'fleet' in name or 'ship' in name:
                category = "🚢 Fleet & Ship Management"
            elif 'elo' in name or 'rating' in name or 'stats' in name or 'leaderboard' in name:
                category = "📊 Rankings & Stats"
            elif 'document' in name or 'doc' in name:
                category = "📄 Documents"
            elif name in ['logo', 'extra', 'owner']:
                category = "🏆 Team Management"
            else:
                category = "📦 Other Commands"

            if category not in commands_by_category:
                commands_by_category[category] = []

            commands_by_category[category].append(command.name)

            # Add subcommands
            if command.name == "matches":
                commands_by_category[category].extend([
                    "matches.schedule", "matches.list", "matches.find",
                    "matches.edit", "matches.record", "matches.cancel",
                    "matches.delete", "matches.bulk"
                ])
            elif command.name == "map":
                commands_by_category[category].extend([
                    "map.add", "map.edit", "map.delete", "map.view", "map.bulk"
                ])

        # Sort commands
        for category in commands_by_category:
            commands_by_category[category].sort(key=lambda x: (x.split('.')[0], x))

    return commands_by_category


# ========================================
# COMMAND REGISTRATION
# ========================================

def register_command_manager(bot):
    """Register command management commands"""

    @bot.tree.command(
        name="managecommands",
        description="[ADMIN] Control which commands are visible to users",
        guilds=GUILD_OBJS
    )
    async def manage_commands(interaction: Interaction):
        """Main command management interface"""
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "❌ You need Administrator permission to use this command.",
                ephemeral=True
            )
            return

        try:
            all_commands = get_all_commands(bot)
            view = CommandManagerView(all_commands, bot, interaction.guild.id, interaction.guild.name)
            embed = view.create_embed()
            await interaction.response.send_message(embed=embed, view=view, ephemeral=False)
        except Exception as e:
            bot_logger.error(f"Error in managecommands: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ An error occurred: {str(e)}", ephemeral=True)

    bot_logger.info("Command visibility manager registered (Per-Server Version)")
    return bot


# ========================================
# INITIALIZATION
# ========================================

async def initialize_command_permissions(bot):
    """
    Call this when bot starts to sync initial permissions.
    Ensures disabled commands are hidden from the start.
    """
    bot_logger.info("Initializing per-server command permissions...")
    success = await sync_command_permissions(bot)
    if success:
        bot_logger.info("Per-server command permissions initialized successfully")
    return success