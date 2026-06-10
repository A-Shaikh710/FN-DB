# config.py
import os
from dotenv import load_dotenv
import discord
import sys

# Load environment variables
load_dotenv()

# ============ BOT CONFIGURATION ============
TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GUILD_IDS = [int(gid.strip()) for gid in os.getenv("GUILD_IDS", "").split(",")]
GUILD_OBJS = [discord.Object(id=gid) for gid in GUILD_IDS]

if not TOKEN or not GUILD_IDS:
    raise ValueError("DISCORD_BOT_TOKEN or GUILD_IDS not found in .env")

# Bot Manager Role (change to match your server's role)
BOT_MANAGER_ROLE = "Bot Manager"

# ============ FILE PATHS ============
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "resources", "templates")
FONT_DIR = os.path.join(BASE_DIR, "resources", "fonts")
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "logs")

# Create directories if they don't exist
for path in [TEMPLATE_PATH, FONT_DIR, DATA_DIR, LOG_DIR]:
    os.makedirs(path, exist_ok=True)

# ============ DATA FILE PATHS ============
TEAMS_FILE = os.path.join(DATA_DIR, "teams.csv")
TEAMS_JSON_FILE = os.path.join(DATA_DIR, "teams.json")
TOURNAMENTS_FILE = os.path.join(DATA_DIR, "tournaments.json")
MATCHES_FILE = os.path.join(DATA_DIR, "matches.json")
DOCUMENTS_FILE = os.path.join(DATA_DIR, "documents.json")
PRESETSFILE = os.path.join(DATA_DIR, "presets.json")
SHIPTIERSFILE = os.path.join(DATA_DIR, "ship_tiers.json")

# ============ MAP MODULE FILES ============
MAPS_FILE = os.path.join(DATA_DIR, "maps.json")
MAP_WEEKS_FILE = os.path.join(DATA_DIR, "mapweeks.json")
TOURNAMENT_MAPS_FILE = os.path.join(DATA_DIR, "tournamentmaps.json")
MAP_VOTES_FILE = os.path.join(DATA_DIR, "map_votes.json")

# ============ MVP MODULE FILES ============
MVP_VOTES_FILE = os.path.join(DATA_DIR, "mvp_votes.json")

# ==============================
# FLEET VALIDATOR CONFIGURATION
# ==============================

# Fleet validation settings
POINT_BUDGET = 153  # Total points per fleet (9v9 budget)
REQUIRED_SHIPS = 9  # Required number of ships per fleet
ALLOW_DUPLICATES = True  # Allow duplicate ships in fleet

# Complete ship list organized by class with point values
SHIP_CLASSES = {
    # =============== DESTROYERS (9 ships) ===============
    "Vampire II": 23,
    "Z-52": 22,
    "Gdansk": 20,
    "Halland": 18,
    "Daring": 17,
    "Gearing": 16,
    "Khabarovsk": 15,
    "Kleber": 14,
    "Shimakaze": 13,

    # =============== CRUISERS (19 ships) ===============
    "Gouden Leeuw": 22,
    "Defence": 20,
    "Venezia": 20,
    "Brisbane": 19,  # (B) variant
    "Minotaur": 19,
    "Des Moines": 19,
    "Stalingrad": 18,
    "Worcester": 17,
    "Puerto Rico": 17,
    "Hindenburg": 17,
    "Alaska": 17,  # (B) variant
    "Napoli": 17,  # (B) variant
    "Castilla": 16,
    "Henri IV": 16,
    "Jinan": 15,
    "Colbert": 13,
    "Zaō": 11,
    "Yoshino": 11,
    "Sevastopol": 12,

    # =============== BATTLESHIPS (16 ships) ===============
    "Louisiana": 23,
    "Preußen": 23,
    "Ruggiero Lauria": 23,
    "Yamato": 20,
    "Montana": 19,  # BA variant
    "Ohio": 19,
    "Cristoforo Colombo": 18,
    "Conqueror": 17,
    "Vermont": 17,
    "Montana (standard)": 15,
    "Schlieffen": 14,
    "Bourgogne": 13,
    "Großer Kurfürst": 12,
    "Aki": 22,  # (SE) variant
    "Incomparable": 21,  # (SE) variant
    "Rhode Island": 20,
}

# Ship classes grouped by type for easy reference
SHIP_BY_TYPE = {
    "Destroyer": {
        "Vampire II": 23,
        "Z-52": 22,
        "Gdansk": 20,
        "Halland": 18,
        "Daring": 17,
        "Gearing": 16,
        "Khabarovsk": 15,
        "Kleber": 14,
        "Shimakaze": 13,
    },
    "Cruiser": {
        "Gouden Leeuw": 22,
        "Defence": 20,
        "Venezia": 20,
        "Brisbane": 19,
        "Minotaur": 19,
        "Des Moines": 19,
        "Stalingrad": 18,
        "Worcester": 17,
        "Puerto Rico": 17,
        "Hindenburg": 17,
        "Alaska": 17,
        "Napoli": 17,
        "Castilla": 16,
        "Henri IV": 16,
        "Jinan": 15,
        "Colbert": 13,
        "Zaō": 11,
        "Yoshino": 11,
        "Sevastopol": 12,
    },
    "Battleship": {
        "Louisiana": 23,
        "Preußen": 23,
        "Ruggiero Lauria": 23,
        "Yamato": 20,
        "Montana": 19,
        "Ohio": 19,
        "Cristoforo Colombo": 18,
        "Conqueror": 17,
        "Vermont": 17,
        "Montana (standard)": 15,
        "Schlieffen": 14,
        "Bourgogne": 13,
        "Großer Kurfürst": 12,
        "Aki": 22,
        "Incomparable": 21,
        "Rhode Island": 20,
    }
}

# Statistics
TOTAL_SHIPS_IN_LIST = 44
TOTAL_POINTS_AVAILABLE = 695  # Sum of all ship points
AVERAGE_SHIP_VALUE = round(TOTAL_POINTS_AVAILABLE / TOTAL_SHIPS_IN_LIST, 1)

# ============ CSV FIELDS ============
TEAMS_CSV_FIELDS = [
    "callsign", "name", "region", "points",
    "logo_url", "leader", "team_rep", "ban_rep",
    "owner_id", "contacts", "active_times"
]

# ============ LOGGING ============
LOG_FILE = os.path.join(LOG_DIR, "bot.log")
MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MB
BACKUP_LOG_COUNT = 3

# ============ WINDOWS UTF-8 SUPPORT ============
if os.name == "nt":
    os.system("chcp 65001")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
