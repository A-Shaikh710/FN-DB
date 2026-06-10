# FN-DB-Bot

A Discord bot for running tournament operations without juggling spreadsheets, scattered notes, and one-off admin tools.

FN-DB helps staff manage teams, tournaments, matches, maps, documents, fleet presets, lineup validation, command permissions, and stats from inside Discord.

***

## What it does

This bot is built for organized competitive communities that need structure, not just utility commands.

It brings together:
- team management
- tournament setup
- match scheduling and reporting
- map and map-week administration
- fleet preset and ship-tier management
- lineup validation tools
- document tracking
- per-server command visibility controls
- stats and admin utilities
- caching, indexing, and structured logging for better reliability

***

## Features

- Team creation, editing, lookup, and deletion
- Tournament creation and maintenance
- Match storage, lookup, updates, and deletion
- Map pool and tournament map management
- Map week tracking and map vote storage
- Document records tied to tournaments and languages
- Fleet preset management and ship tier configuration
- Lineup validation tools for tournament rulesets
- Per-server command visibility and role-based command restrictions
- Slash-command, button, and modal interaction logging
- Async JSON persistence with atomic writes
- In-memory caching and index-based lookups for faster access

***

## Architecture

### Modular feature loading

The bot loads its major feature sets as separate modules during startup. Current feature initialization covers:
- teams
- tournaments
- documents
- maps
- matches
- admin tools
- lineup and fleet presets
- stats
- command visibility management

### Central data layer

A shared `DataManager` acts as the bot's single source of truth. It loads and saves teams, tournaments, maps, matches, presets, ship tiers, map weeks, tournament maps, documents, and votes while using async locks to reduce race conditions.

### Performance and safety

The project uses TTL-based caching for frequently requested data and maintains lookup indexes for teams, matches, and map-week records. Data is saved with temp-file writes and atomic replacement to reduce the chance of corrupted JSON files.

***

## Project structure

```text
TFN-DB-Bot/
├── main.py                 # Bot startup, feature loading, sync, lifecycle
├── config.py               # Environment variables, file paths, ruleset config
├── data_manager.py         # Async persistence, indexes, cache-aware access
├── cache_manager.py        # TTL cache for repeated reads
├── command_manager.py      # Per-server command visibility controls
├── command_logger.py       # Logs commands, buttons, and modals
├── admin.py                # Admin slash commands and bot utilities
├── teams.py                # Team workflows
├── tournaments.py          # Tournament workflows
├── matches.py              # Match scheduling and reporting
├── maps.py                 # Map and map-week workflows
├── documents.py            # Tournament document management
├── lineup_presets.py       # Fleet presets and lineup validation
├── stats.py                # Statistics and reporting
├── form_manager.py         # Form lifecycle helpers
├── utils.py                # Shared helpers and logging utilities
├── data/                   # JSON storage files
├── logs/                   # Runtime and interaction logs
└── resources/              # Templates and fonts
```

***

## Data storage

The bot stores its working data in JSON files under `data/`.

Tracked datasets include:
- teams
- tournaments
- matches
- maps
- map weeks
- tournament maps
- map votes
- documents
- fleet presets
- ship tiers
- MVP votes
- command permissions

This makes the project simple to run and easy to back up, while the async save flow and atomic writes help make file-based storage safer.

***

## Command system

The project is built around Discord slash commands and interactive components.

It supports:
- slash commands for feature modules
- button and modal workflows for richer admin actions
- manual command sync tools
- per-server command hiding and visibility control
- optional role-based access rules for specific commands

One of the more useful admin features is the command manager, which lets staff hide or show commands per server instead of treating every guild the same.

***

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

Create a `.env` file with the bot token and guild IDs.

Example:

```env
DISCORD_BOT_TOKEN=your_bot_token_here
GUILD_IDS=123456789012345678,987654321098765432
```

### 3. Run the bot

```bash
python main.py
```

On startup, the bot loads its data layer, registers feature modules, initializes command visibility settings, and syncs slash commands to the configured guilds.

***

## Why this project stands out

This is not just a helper bot with a long command list. It is an operations bot built around the day-to-day work of running tournaments: keeping team records clean, tracking matches, handling maps and documents, validating lineups, and giving admins control over what each server can use.

The codebase also shows attention to maintainability through modular features, a central async data layer, cached reads, indexed lookups, and separate logging for commands, buttons, and modals.