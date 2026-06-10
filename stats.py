import discord
from discord import ui, Interaction, app_commands
import json
import os
import csv
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Optional, Dict, List, Tuple

from config import GUILD_OBJS, DATA_DIR
from utils import bot_logger, load_json, save_json
from data_manager import data_manager

# Global variables
bot = None
stats_data = {}

STATS_FILE = os.path.join(DATA_DIR, "tournament_stats.json")
MATCHES_FILE = os.path.join(DATA_DIR, "matches.json")
TEAMS_FILE = os.path.join(DATA_DIR, "teams.json")


# ============ FILE OPERATIONS ============
def save_stats(data):
    """Save tournament statistics"""
    try:
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception as e:
        bot_logger.error(f"Error saving stats: {e}")

async def load_stats():
    """Load tournament statistics - NOW USES DATAMANAGER"""
    # TODO: Add tournament_stats.json to DataManager later
    # For now, keep direct file access
    global stats_data
    try:
        with open(STATS_FILE, 'r', encoding='utf-8') as f:
            content = f.read().strip()
            if not content:
                return {}
            stats_data = json.loads(content)
            return stats_data
    except FileNotFoundError:
        bot_logger.warning(f"Stats file not found at {STATS_FILE}, starting fresh")
        return {}
    except json.JSONDecodeError:
        bot_logger.error("tournament_stats.json is corrupted")
        return {}

async def load_matches():
    """Load matches from JSON file - NOW USES DATAMANAGER"""
    return await data_manager.get_matches()

async def load_teams():
    """Load teams from JSON file - NOW USES DATAMANAGER"""
    return await data_manager.get_teams()

# ============ STATISTICS CALCULATION ============

async def recalculate_all_stats():  # ✅ Add async
    """Recalculate all tournament statistics from matches"""
    global stats_data

    matches = await load_matches()  # ✅ Add await
    completed_matches = [m for m in matches if m.get("status") == "Completed"]

    stats_data = {}

    for match in completed_matches:
        tournament = match.get("tournament", "Unknown")
        winner = match.get("winner", "")
        team1 = match.get("team1", "")
        team2 = match.get("team2", "")
        maps = match.get("maps", [])
        week = match.get("week", "")
        date = match.get("date_completed", "")

        # Initialize tournament stats
        if tournament not in stats_data:
            stats_data[tournament] = {
                "total_matches": 0,
                "total_teams": set(),
                "team_stats": {},
                "map_stats": {},
                "weekly_stats": {},
                "head_to_head": {}
            }

        stats_data[tournament]["total_matches"] += 1
        stats_data[tournament]["total_teams"].add(team1)
        stats_data[tournament]["total_teams"].add(team2)

        # Team stats
        for team in [team1, team2]:
            if team not in stats_data[tournament]["team_stats"]:
                stats_data[tournament]["team_stats"][team] = {
                    "matches_played": 0,
                    "wins": 0,
                    "losses": 0,
                    "maps_won": 0,
                    "maps_lost": 0,
                    "opponents_faced": set(),
                    "maps_played": defaultdict(lambda: {"wins": 0, "losses": 0})
                }

            stats_data[tournament]["team_stats"][team]["matches_played"] += 1
            stats_data[tournament]["team_stats"][team]["opponents_faced"].add(team2 if team == team1 else team1)

            # Count maps
            for m in maps:
                stats_data[tournament]["team_stats"][team]["maps_played"][m]
                if team == winner:
                    stats_data[tournament]["team_stats"][team]["maps_won"] += 1
                    stats_data[tournament]["team_stats"][team]["maps_played"][m]["wins"] += 1
                else:
                    stats_data[tournament]["team_stats"][team]["maps_lost"] += 1
                    stats_data[tournament]["team_stats"][team]["maps_played"][m]["losses"] += 1

            if team == winner:
                stats_data[tournament]["team_stats"][team]["wins"] += 1
            else:
                stats_data[tournament]["team_stats"][team]["losses"] += 1

        # Map stats
        for m in maps:
            if m not in stats_data[tournament]["map_stats"]:
                stats_data[tournament]["map_stats"][m] = {"plays": 0, "appearances": 0}
            stats_data[tournament]["map_stats"][m]["plays"] += 1
            stats_data[tournament]["map_stats"][m]["appearances"] += 1

        # Weekly stats
        if week:
            if week not in stats_data[tournament]["weekly_stats"]:
                stats_data[tournament]["weekly_stats"][week] = {
                    "total_matches": 0,
                    "teams_participated": set(),
                    "maps_used": []
                }
            stats_data[tournament]["weekly_stats"][week]["total_matches"] += 1
            stats_data[tournament]["weekly_stats"][week]["teams_participated"].add(team1)
            stats_data[tournament]["weekly_stats"][week]["teams_participated"].add(team2)
            stats_data[tournament]["weekly_stats"][week]["maps_used"].extend(maps)

        # Head-to-head
        matchup_key = " vs ".join(sorted([team1, team2]))
        if matchup_key not in stats_data[tournament]["head_to_head"]:
            stats_data[tournament]["head_to_head"][matchup_key] = {
                team1: 0,
                team2: 0
            }
        stats_data[tournament]["head_to_head"][matchup_key][winner] += 1

    # Convert sets to lists for JSON serialization
    for tournament in stats_data:
        stats_data[tournament]["total_teams"] = list(stats_data[tournament]["total_teams"])

        for team in stats_data[tournament]["team_stats"]:
            stats_data[tournament]["team_stats"][team]["opponents_faced"] = list(
                stats_data[tournament]["team_stats"][team]["opponents_faced"]
            )
            # Convert defaultdict to regular dict
            maps_played_dict = {}
            for map_name, stats in stats_data[tournament]["team_stats"][team]["maps_played"].items():
                maps_played_dict[map_name] = stats
            stats_data[tournament]["team_stats"][team]["maps_played"] = maps_played_dict

        for week in stats_data[tournament]["weekly_stats"]:
            stats_data[tournament]["weekly_stats"][week]["teams_participated"] = list(
                stats_data[tournament]["weekly_stats"][week]["teams_participated"]
            )

    save_stats(stats_data)
    bot_logger.info(f"✅ Recalculated stats for {len(stats_data)} tournaments")
    return stats_data


def get_team_stats(tournament: str, team: str) -> Optional[Dict]:
    """Get detailed stats for a team in a tournament"""
    if tournament not in stats_data or team not in stats_data[tournament]["team_stats"]:
        return None

    team_data = stats_data[tournament]["team_stats"][team]
    matches_played = team_data["matches_played"]

    if matches_played == 0:
        return team_data

    team_data["win_rate"] = (team_data["wins"] / matches_played) * 100
    team_data["map_win_rate"] = (team_data["maps_won"] / (team_data["maps_won"] + team_data["maps_lost"]) * 100) if (
                                                                                                                                team_data[
                                                                                                                                    "maps_won"] +
                                                                                                                                team_data[
                                                                                                                                    "maps_lost"]) > 0 else 0

    return team_data


def get_tournament_leaderboard(tournament: str, sort_by: str = "wins") -> List[Tuple[str, Dict]]:
    """Get leaderboard for a tournament"""
    if tournament not in stats_data:
        return []

    teams = []
    for team, data in stats_data[tournament]["team_stats"].items():
        team_copy = dict(data)
        team_copy["win_rate"] = (data["wins"] / data["matches_played"] * 100) if data["matches_played"] > 0 else 0
        teams.append((team, team_copy))

    # Sort by requested stat
    if sort_by == "wins":
        teams.sort(key=lambda x: x[1]["wins"], reverse=True)
    elif sort_by == "win_rate":
        teams.sort(key=lambda x: x[1]["win_rate"], reverse=True)
    elif sort_by == "matches_played":
        teams.sort(key=lambda x: x[1]["matches_played"], reverse=True)

    return teams


def get_map_statistics(tournament: str) -> Dict:
    """Get map statistics for a tournament"""
    if tournament not in stats_data:
        return {}

    map_stats = stats_data[tournament]["map_stats"]
    sorted_maps = sorted(map_stats.items(), key=lambda x: x[1]["plays"], reverse=True)

    return dict(sorted_maps)


def get_head_to_head(tournament: str, team1: str, team2: str) -> Optional[Dict]:
    """Get head-to-head record between two teams"""
    if tournament not in stats_data:
        return None

    matchup_key = " vs ".join(sorted([team1, team2]))

    if matchup_key not in stats_data[tournament]["head_to_head"]:
        return None

    return stats_data[tournament]["head_to_head"][matchup_key]


def get_weekly_summary(tournament: str, week: str) -> Optional[Dict]:
    """Get statistics for a specific week"""
    if tournament not in stats_data or week not in stats_data[tournament]["weekly_stats"]:
        return None

    return stats_data[tournament]["weekly_stats"][week]


def get_tournament_overview(tournament: str) -> Optional[Dict]:
    """Get overall statistics for a tournament"""
    if tournament not in stats_data:
        return None

    data = stats_data[tournament]

    return {
        "total_matches": data["total_matches"],
        "total_teams": len(data["total_teams"]),
        "total_maps": len(data["map_stats"]),
        "total_weeks": len(data["weekly_stats"]),
        "teams": data["total_teams"]
    }


# ============ DISCORD COMMANDS ============

async def init_stats_module(bot_ref):  # ✅ Add async
    """Initialize stats module and register commands"""
    global bot, stats_data
    bot = bot_ref
    stats_data = await load_stats()  # ✅ Add await

    if not stats_data:
        bot_logger.info("First run - Calculating stats from matches...")
        await recalculate_all_stats()  # ✅ Add await if it uses load_matches()

    @bot.tree.command(name="teamstats", description="Get detailed stats for a team", guilds=GUILD_OBJS)
    @app_commands.describe(
        tournament="Tournament name",
        team="Team callsign"
    )
    async def _team_stats(interaction: Interaction, tournament: str, team: str):
        try:
            stats = get_team_stats(tournament.upper(), team.upper())

            if not stats:
                await interaction.response.send_message(
                    f"❌ No stats found for **{team}** in **{tournament}**",
                    ephemeral=True
                )
                return

            win_rate = (stats["wins"] / stats["matches_played"] * 100) if stats["matches_played"] > 0 else 0
            map_win_rate = stats.get("map_win_rate", 0)

            embed = discord.Embed(
                title=f"📊 {team} Stats - {tournament}",
                color=discord.Color.blue()
            )
            embed.add_field(name="Matches Played", value=stats["matches_played"], inline=True)
            embed.add_field(name="Wins", value=stats["wins"], inline=True)
            embed.add_field(name="Losses", value=stats["losses"], inline=True)
            embed.add_field(name="Win Rate", value=f"{win_rate:.1f}%", inline=True)
            embed.add_field(name="Maps Won", value=stats["maps_won"], inline=True)
            embed.add_field(name="Maps Lost", value=stats["maps_lost"], inline=True)
            embed.add_field(name="Map Win Rate", value=f"{map_win_rate:.1f}%", inline=True)
            embed.add_field(name="Unique Opponents", value=len(stats["opponents_faced"]), inline=True)

            # Map breakdown
            maps_played = stats.get("maps_played", {})
            if maps_played:
                map_text = ""
                for map_name, map_stats in sorted(maps_played.items(), key=lambda x: x[1]["wins"], reverse=True)[:5]:
                    total = map_stats["wins"] + map_stats["losses"]
                    rate = (map_stats["wins"] / total * 100) if total > 0 else 0
                    map_text += f"**{map_name}**: {map_stats['wins']}-{map_stats['losses']} ({rate:.0f}%)\n"

                embed.add_field(name="Top 5 Maps", value=map_text, inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting team stats: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="leaderboard", description="Get tournament leaderboard", guilds=GUILD_OBJS)
    @app_commands.describe(
        tournament="Tournament name",
        sort_by="Sort by: wins, win_rate, or matches_played",
        limit="Top N teams to show"
    )
    async def _leaderboard(
            interaction: Interaction,
            tournament: str,
            sort_by: str = "wins",
            limit: int = 10
    ):
        try:
            leaderboard = get_tournament_leaderboard(tournament.upper(), sort_by.lower())

            if not leaderboard:
                await interaction.response.send_message(
                    f"❌ No stats found for **{tournament}**",
                    ephemeral=True
                )
                return

            leaderboard = leaderboard[:limit]

            embed = discord.Embed(
                title=f"🏆 {tournament} Leaderboard (by {sort_by})",
                color=discord.Color.gold()
            )

            leaderboard_text = ""
            for rank, (team, stats) in enumerate(leaderboard, 1):
                win_rate = (stats["wins"] / stats["matches_played"] * 100) if stats["matches_played"] > 0 else 0

                if rank == 1:
                    medal = "🥇"
                elif rank == 2:
                    medal = "🥈"
                elif rank == 3:
                    medal = "🥉"
                else:
                    medal = f"{rank}."

                leaderboard_text += f"{medal} **{team}**: {stats['wins']}-{stats['losses']} ({win_rate:.1f}%)\n"

            embed.description = leaderboard_text
            embed.set_footer(text=f"Updated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting leaderboard: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="mapstats", description="Get map statistics for a tournament", guilds=GUILD_OBJS)
    @app_commands.describe(tournament="Tournament name")
    async def _map_stats(interaction: Interaction, tournament: str):
        try:
            maps = get_map_statistics(tournament.upper())

            if not maps:
                await interaction.response.send_message(
                    f"❌ No map data found for **{tournament}**",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"🗺️ {tournament} Map Statistics",
                color=discord.Color.green()
            )

            map_text = ""
            for rank, (map_name, stats) in enumerate(
                    sorted(maps.items(), key=lambda x: x[1]["plays"], reverse=True)[:15], 1):
                map_text += f"{rank}. **{map_name}**: {stats['plays']} matches\n"

            embed.description = map_text
            embed.set_footer(text=f"Total unique maps: {len(maps)}")

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting map stats: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="headtohead", description="Get head-to-head record between two teams", guilds=GUILD_OBJS)
    @app_commands.describe(
        tournament="Tournament name",
        team1="First team",
        team2="Second team"
    )
    async def _head_to_head(interaction: Interaction, tournament: str, team1: str, team2: str):
        try:
            record = get_head_to_head(tournament.upper(), team1.upper(), team2.upper())

            if not record:
                await interaction.response.send_message(
                    f"❌ No head-to-head record found for **{team1}** vs **{team2}** in **{tournament}**",
                    ephemeral=True
                )
                return

            t1_wins = record.get(team1.upper(), 0)
            t2_wins = record.get(team2.upper(), 0)

            embed = discord.Embed(
                title=f"⚔️ {team1} vs {team2}",
                color=discord.Color.purple()
            )
            embed.add_field(name=f"**{team1}** Wins", value=t1_wins, inline=True)
            embed.add_field(name=f"**{team2}** Wins", value=t2_wins, inline=True)
            embed.add_field(name="Total Matches", value=t1_wins + t2_wins, inline=True)

            if t1_wins > t2_wins:
                embed.add_field(name="Series Leader", value=f"**{team1}** leads {t1_wins}-{t2_wins}", inline=False)
            elif t2_wins > t1_wins:
                embed.add_field(name="Series Leader", value=f"**{team2}** leads {t2_wins}-{t1_wins}", inline=False)
            else:
                embed.add_field(name="Series Status", value="🔗 Tied", inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting h2h: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="weekstats", description="Get statistics for a specific week", guilds=GUILD_OBJS)
    @app_commands.describe(
        tournament="Tournament name",
        week="Week label (e.g., Week 1, Week 2)"
    )
    async def _week_stats(interaction: Interaction, tournament: str, week: str):
        try:
            week_data = get_weekly_summary(tournament.upper(), week)

            if not week_data:
                await interaction.response.send_message(
                    f"❌ No data found for **{week}** in **{tournament}**",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"📅 {tournament} - {week}",
                color=discord.Color.orange()
            )
            embed.add_field(name="Matches Played", value=week_data["total_matches"], inline=True)
            embed.add_field(name="Teams Participated", value=len(week_data["teams_participated"]), inline=True)

            # Count map usage
            maps_used = week_data.get("maps_used", [])
            if maps_used:
                unique_maps = list(set(maps_used))
                embed.add_field(name="Unique Maps Used", value=len(unique_maps), inline=True)

                # Most used map
                from collections import Counter
                map_counts = Counter(maps_used)
                most_used = map_counts.most_common(1)[0]
                embed.add_field(name="Most Used Map", value=f"**{most_used[0]}** ({most_used[1]} times)", inline=False)

            # List participating teams
            if week_data["teams_participated"]:
                teams_str = ", ".join(sorted(week_data["teams_participated"]))
                embed.add_field(name="Teams", value=teams_str, inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting week stats: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="tournamentoverview", description="Get overview of a tournament", guilds=GUILD_OBJS)
    @app_commands.describe(tournament="Tournament name")
    async def _tournament_overview(interaction: Interaction, tournament: str):
        try:
            overview = get_tournament_overview(tournament.upper())

            if not overview:
                await interaction.response.send_message(
                    f"❌ No data found for **{tournament}**",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"📊 {tournament} Overview",
                color=discord.Color.blurple()
            )
            embed.add_field(name="Total Matches", value=overview["total_matches"], inline=True)
            embed.add_field(name="Teams Participated", value=overview["total_teams"], inline=True)
            embed.add_field(name="Unique Maps", value=overview["total_maps"], inline=True)
            embed.add_field(name="Weeks Played", value=overview["total_weeks"], inline=True)

            if overview["teams"]:
                teams_str = ", ".join(sorted(overview["teams"])[:10])
                if len(overview["teams"]) > 10:
                    teams_str += f", ... and {len(overview['teams']) - 10} more"
                embed.add_field(name="Teams", value=teams_str, inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error getting tournament overview: {e}")
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="refreshstats", description="Recalculate all statistics from matches (admin only)",
                      guilds=GUILD_OBJS)
    async def _refresh_stats(interaction: Interaction):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Admin only.", ephemeral=True)
            return

        try:
            await interaction.response.defer(ephemeral=True)
            await recalculate_all_stats()

            embed = discord.Embed(
                title="✅ Statistics Refreshed",
                description=f"Processed {len(stats_data)} tournaments",
                color=discord.Color.green()
            )

            for tournament, data in stats_data.items():
                embed.add_field(
                    name=tournament,
                    value=f"{data['total_matches']} matches | {len(data['total_teams'])} teams",
                    inline=False
                )

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            bot_logger.error(f"Error refreshing stats: {e}")
            await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)

    @bot.tree.command(name="exportstats", description="Export tournament statistics to CSV (admin only)",
                      guilds=GUILD_OBJS)
    @app_commands.describe(tournament="Tournament to export")
    async def _export_stats(interaction: Interaction, tournament: str):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Admin only.", ephemeral=True)
            return

        try:
            await interaction.response.defer(ephemeral=True)

            leaderboard = get_tournament_leaderboard(tournament.upper())

            if not leaderboard:
                await interaction.followup.send(f"❌ No stats for {tournament}", ephemeral=True)
                return

            export_file = os.path.join(DATA_DIR,
                                       f"stats_{tournament.upper()}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv")

            with open(export_file, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Rank", "Team", "Matches", "Wins", "Losses", "Win Rate %", "Maps Won", "Maps Lost",
                                 "Map Win Rate %"])

                for rank, (team, stats) in enumerate(leaderboard, 1):
                    win_rate = (stats["wins"] / stats["matches_played"] * 100) if stats["matches_played"] > 0 else 0
                    map_win_rate = stats.get("map_win_rate", 0)

                    writer.writerow([
                        rank,
                        team,
                        stats["matches_played"],
                        stats["wins"],
                        stats["losses"],
                        f"{win_rate:.2f}",
                        stats["maps_won"],
                        stats["maps_lost"],
                        f"{map_win_rate:.2f}"
                    ])

            await interaction.followup.send(
                f"✅ Exported {len(leaderboard)} teams",
                file=discord.File(export_file),
                ephemeral=True
            )

        except Exception as e:
            bot_logger.error(f"Error exporting stats: {e}")
            await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)

    bot_logger.info("✅ Statistics tracker module loaded (9 commands)")