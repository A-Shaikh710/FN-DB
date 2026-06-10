"""
Extended command usage logger - tracks commands, button clicks, and modal submissions.
Each interaction type logs to its own separate file for better organization.
"""

import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from discord import Interaction, InteractionType
import os

# ========================================
# LOGGER SETUP
# ========================================

# Create logs directory if it doesn't exist
log_dir = "logs"
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

# ========================================
# COMMAND LOGGER (logs/commands.log)
# ========================================
command_logger = logging.getLogger("command_usage")
command_logger.setLevel(logging.INFO)
command_logger.propagate = False

command_handler = RotatingFileHandler(
    os.path.join(log_dir, "commands.log"),
    maxBytes=10 * 1024 * 1024,  # 10 MB
    backupCount=10,
    encoding="utf-8"
)
command_formatter = logging.Formatter(
    "%(asctime)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
command_handler.setFormatter(command_formatter)
command_logger.addHandler(command_handler)

# ========================================
# BUTTON LOGGER (logs/buttons.log)
# ========================================
button_logger = logging.getLogger("button_usage")
button_logger.setLevel(logging.INFO)
button_logger.propagate = False

button_handler = RotatingFileHandler(
    os.path.join(log_dir, "buttons.log"),
    maxBytes=10 * 1024 * 1024,  # 10 MB
    backupCount=10,
    encoding="utf-8"
)
button_formatter = logging.Formatter(
    "%(asctime)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
button_handler.setFormatter(button_formatter)
button_logger.addHandler(button_handler)

# ========================================
# MODAL LOGGER (logs/modals.log)
# ========================================
modal_logger = logging.getLogger("modal_usage")
modal_logger.setLevel(logging.INFO)
modal_logger.propagate = False

modal_handler = RotatingFileHandler(
    os.path.join(log_dir, "modals.log"),
    maxBytes=10 * 1024 * 1024,  # 10 MB
    backupCount=10,
    encoding="utf-8"
)
modal_formatter = logging.Formatter(
    "%(asctime)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
modal_handler.setFormatter(modal_formatter)
modal_logger.addHandler(modal_handler)


# ========================================
# LOGGING FUNCTIONS
# ========================================

def log_command_usage(interaction: Interaction, command_name: str, parameters: dict = None):
    """Log slash command usage."""
    try:
        user = interaction.user
        user_name = f"{user.name}#{user.discriminator}" if user.discriminator != "0" else user.name
        user_id = user.id

        guild_name = interaction.guild.name if interaction.guild else "DM"
        guild_id = interaction.guild.id if interaction.guild else "N/A"

        params_str = ""
        if parameters:
            filtered_params = {k: v for k, v in parameters.items() if v is not None}
            if filtered_params:
                param_parts = [f"{k}={v}" for k, v in filtered_params.items()]
                params_str = f" | Params: {', '.join(param_parts)}"

        log_message = (
            f"{user_name} | {user_id} | "
            f"{guild_name} | {guild_id} | "
            f"/{command_name}{params_str}"
        )

        command_logger.info(log_message)

    except Exception as e:
        command_logger.error(f"Error logging command: {e}")


def log_button_click(interaction: Interaction, button_custom_id: str):
    """Log button click usage."""
    try:
        user = interaction.user
        user_name = f"{user.name}#{user.discriminator}" if user.discriminator != "0" else user.name
        user_id = user.id

        guild_name = interaction.guild.name if interaction.guild else "DM"
        guild_id = interaction.guild.id if interaction.guild else "N/A"

        channel_name = interaction.channel.name if interaction.channel else "N/A"

        log_message = (
            f"{user_name} | {user_id} | "
            f"{guild_name} | {guild_id} | "
            f"{channel_name} | "
            f"Button: {button_custom_id}"
        )

        button_logger.info(log_message)

    except Exception as e:
        button_logger.error(f"Error logging button: {e}")


def log_modal_submission(interaction: Interaction, modal_custom_id: str, field_values: dict = None):
    """Log modal submission usage."""
    try:
        user = interaction.user
        user_name = f"{user.name}#{user.discriminator}" if user.discriminator != "0" else user.name
        user_id = user.id

        guild_name = interaction.guild.name if interaction.guild else "DM"
        guild_id = interaction.guild.id if interaction.guild else "N/A"

        # Format field values (truncate long values for readability)
        fields_str = ""
        if field_values:
            field_parts = []
            for k, v in field_values.items():
                # Truncate long values
                val_str = str(v)
                if len(val_str) > 50:
                    val_str = val_str[:47] + "..."
                field_parts.append(f"{k}={val_str}")
            fields_str = f" | Fields: {', '.join(field_parts)}"

        log_message = (
            f"{user_name} | {user_id} | "
            f"{guild_name} | {guild_id} | "
            f"Modal: {modal_custom_id}{fields_str}"
        )

        modal_logger.info(log_message)

    except Exception as e:
        modal_logger.error(f"Error logging modal: {e}")


# ========================================
# UNIFIED INTERACTION LOGGER (OPTIONAL)
# ========================================

def log_interaction(interaction: Interaction):
    """
    Automatically route interaction to the appropriate logger.
    This is a convenience function that detects the interaction type.
    """
    try:
        if interaction.type == InteractionType.application_command:
            # Slash command
            if interaction.command:
                command_name = interaction.command.name
                params = {}
                if hasattr(interaction, 'namespace'):
                    params = {
                        key: value for key, value in interaction.namespace.__dict__.items()
                        if not key.startswith('_') and value is not None
                    }
                log_command_usage(interaction, command_name, params)

        elif interaction.type == InteractionType.component:
            # Button click
            custom_id = interaction.data.get('custom_id', 'unknown')
            log_button_click(interaction, custom_id)

        elif interaction.type == InteractionType.modal_submit:
            # Modal submission
            custom_id = interaction.data.get('custom_id', 'unknown')

            # Extract field values
            field_values = {}
            if 'components' in interaction.data:
                for action_row in interaction.data['components']:
                    for component in action_row.get('components', []):
                        field_id = component.get('custom_id', 'unknown')
                        field_value = component.get('value', '')
                        field_values[field_id] = field_value

            log_modal_submission(interaction, custom_id, field_values)

    except Exception as e:
        command_logger.error(f"Error in log_interaction: {e}")