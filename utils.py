# utils.py
import os
import json
import csv
import logging
from logging.handlers import RotatingFileHandler
import sys
import discord
from discord import Interaction
import psutil
from typing import List, Dict, Tuple, Optional, Any
from lineup_validator import Ship, FleetConfig, FleetValidator, ValidationStatus

from config import (
    LOG_FILE, MAX_LOG_BYTES, BACKUP_LOG_COUNT,
    BOT_MANAGER_ROLE
)

# ============ LOGGER SETUP ============

bot_logger = logging.getLogger("discord_bot")
bot_logger.setLevel(logging.INFO)

# Rotating File Handler
file_handler = RotatingFileHandler(
    LOG_FILE,
    maxBytes=MAX_LOG_BYTES,
    backupCount=BACKUP_LOG_COUNT,
    encoding="utf-8"
)
file_formatter = logging.Formatter(
    "%(asctime)s - %(levelname)s - %(name)s - %(message)s"
)
file_handler.setFormatter(file_formatter)
bot_logger.addHandler(file_handler)

# Console Handler
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(file_formatter)
bot_logger.addHandler(console_handler)


# ============ PRINT REDIRECTION ============

class PrintLogger:
    """Redirect print() to logger"""

    def write(self, message):
        message = message.strip()
        if message:
            try:
                bot_logger.info(message)
            except UnicodeEncodeError:
                safe_message = message.encode("utf-8", errors="replace").decode("utf-8")
                bot_logger.info(safe_message)

    def flush(self):
        pass


sys.stdout = PrintLogger()
sys.stderr = PrintLogger()


# ============ FILE OPERATIONS ============

def load_csv_with_normalized_headers(file_path: str) -> list:
    """Load CSV with normalized (lowercase, stripped) headers"""
    try:
        with open(file_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            reader.fieldnames = [h.strip().lower() for h in reader.fieldnames or []]
            rows = []
            for row in reader:
                normalized_row = {
                    k.strip().lower(): (v.strip() if isinstance(v, str) else v)
                    for k, v in row.items()
                }
                rows.append(normalized_row)
            return rows
    except FileNotFoundError:
        return []


def load_json(file_path: str, default=None):
    """Load JSON file"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else {}


def save_json(file_path: str, data):
    """Save data to JSON file"""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def save_csv(file_path: str, rows: list, fieldnames: list):
    """Save rows to CSV"""
    with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


# ============ STRING UTILITIES ============

def normalize_key(s: str) -> str:
    """Normalize string for comparison (lowercase, stripped)"""
    return (s or "").strip().lower()


def format_points(value) -> str:
    """Format points value (remove trailing zeros)"""
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


# ============ DISCORD UTILITIES ============

def can_manage_team(interaction: Interaction, team: dict) -> bool:
    """Check if user can manage/edit a team"""
    # Admins can always manage
    if interaction.user.guild_permissions.administrator:
        return True

    # Bot Manager role can manage
    if discord.utils.get(interaction.user.roles, name=BOT_MANAGER_ROLE):
        return True

    # Owner of the team can manage
    if str(interaction.user.id) == str(team.get("owner_id")):
        return True

    return False


# ============ SYSTEM STATS ============

def print_memory_usage():
    """Print current memory usage"""
    process = psutil.Process(os.getpid())
    mem_mb = process.memory_info().rss / 1024 / 1024
    print(f"Memory used: {mem_mb:.2f} MiB")


def print_cpu_usage():
    """Print current CPU usage"""
    system_cpu = psutil.cpu_percent(interval=1)
    process = psutil.Process(os.getpid())
    process_cpu = process.cpu_percent(interval=1)
    print(f"CPU Usage - System: {system_cpu:.2f}%, Process: {process_cpu:.2f}%")


async def send_system_stats(interaction: Interaction, ephemeral: bool = True):
    """Send RAM and CPU stats"""
    process = psutil.Process(os.getpid())
    mem_mb = process.memory_info().rss / 1024 / 1024
    system_cpu = psutil.cpu_percent(interval=0.5)

    msg = (
        f"💾 Memory Used: {mem_mb:.2f} MiB\n"
        f"⚙️ CPU Usage (System): {system_cpu:.2f}%"
    )

    await interaction.followup.send(msg, ephemeral=ephemeral)


async def send_progress(interaction: Interaction, step_name: str, progress_msg=None):
    """Send or update progress message"""
    msg_content = f"📍 Progress: {step_name}"

    if progress_msg is None:
        progress_msg = await interaction.followup.send(msg_content)
    else:
        await progress_msg.edit(content=msg_content)

    return progress_msg


# ============ TEAMS-SPECIFIC FILE OPERATIONS ============

def save_teams_csv():
    """Save global teams list to CSV with fixed headers"""
    from main import teams
    from config import TEAMS_FILE, TEAMS_CSV_FIELDS

    if not teams:
        return

    # Normalize rows - make sure all fields exist
    normalized_rows = []
    for t in teams:
        row = {field: t.get(field, "") for field in TEAMS_CSV_FIELDS}
        # Ensure owner_id is never empty
        if not row.get("owner_id"):
            row["owner_id"] = "system"
        normalized_rows.append(row)

    save_csv(TEAMS_FILE, normalized_rows, TEAMS_CSV_FIELDS)

# ============ DECORATORS ============

def is_admin():
    """Decorator to restrict command to admins only"""

    async def predicate(interaction: Interaction) -> bool:
        return interaction.user.guild_permissions.administrator

    return discord.app_commands.check(predicate)

def check_admin(interaction):
    """
    Helper function to check if user is admin (for inline checks).

    Args:
        interaction: Discord Interaction object

    Returns:
        bool: True if user is admin, False otherwise
    """
    # Check if user has Administrator permission
    if interaction.user.guild_permissions.administrator:
        return True

    # Check if user has Bot Manager role
    from config import BOT_MANAGER_ROLE
    role = discord.utils.get(interaction.user.roles, name=BOT_MANAGER_ROLE)
    return role is not None

# ==============================
# Fleet Validation Helpers
# ==============================

def init_fleet_validator():
    """Initialize and return a fleet validator instance with all ships"""
    from config import POINT_BUDGET, REQUIRED_SHIPS, SHIP_CLASSES, ALLOW_DUPLICATES

    # Create ship objects from config
    ships = [Ship(name, points) for name, points in SHIP_CLASSES.items()]

    # Create config
    config = FleetConfig(
        point_budget=POINT_BUDGET,
        required_ships=REQUIRED_SHIPS,
        allow_duplicates=ALLOW_DUPLICATES
    )

    return FleetValidator(ships, config)


def validate_fleet(ship_names: List[str]) -> dict:
    """
    Validate a fleet selection.

    Args:
        ship_names: List of ship names to validate

    Returns:
        Dictionary with validation result
    """
    from config import POINT_BUDGET

    validator = init_fleet_validator()
    result = validator.validate(ship_names)

    return {
        "valid": result.is_valid,
        "status": result.status.value,
        "message": result.message,
        "total_points": result.total_points,
        "ship_count": result.ship_count,
        "budget": POINT_BUDGET,
        "details": result.details
    }


def get_fleet_suggestions(ship_names: List[str]) -> dict:
    """Get suggestions to fix an invalid fleet"""
    validator = init_fleet_validator()
    return validator.get_suggestions(ship_names)
