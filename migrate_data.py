# migrate_data.py
"""
Data migration script to fix inconsistencies in JSON files
Run this ONCE after Phase 3 implementation
"""

import asyncio
import json
from data_manager import DataManager, data_manager
from utils import bot_logger


async def migrate_teams_data():
    """Fix teams.json field inconsistencies"""
    print("\n🔧 MIGRATING TEAMS DATA...")

    teams = await data_manager.get_teams()
    fixed_count = 0

    for team in teams:
        changed = False

        # Fix: ownerid -> owner_id
        if 'ownerid' in team:
            if 'owner_id' not in team:
                team['owner_id'] = team['ownerid']
            del team['ownerid']
            changed = True

        # Ensure required fields exist with defaults
        defaults = {
            'leader': None,
            'team_rep': None,
            'ban_rep': None,
            'logo_url': None,
            'owner_id': 'system',
            'region': 'Unknown'
        }

        for key, default in defaults.items():
            if key not in team or team[key] == '':
                team[key] = default
                changed = True

        if changed:
            fixed_count += 1

    if fixed_count > 0:
        # Save directly to bypass cache
        data_manager._teams = teams
        await data_manager._save_teams()
        print(f"✅ Fixed {fixed_count} teams")
    else:
        print("✅ Teams data already clean")


async def migrate_maps_data():
    """Fix maps.json field inconsistencies"""
    print("\n🔧 MIGRATING MAPS DATA...")

    maps = await data_manager.get_maps()
    fixed_count = 0

    for map_obj in maps:
        changed = False

        # Fix: imageurl -> image_url
        if 'imageurl' in map_obj:
            if 'image_url' not in map_obj:
                map_obj['image_url'] = map_obj['imageurl']
            del map_obj['imageurl']
            changed = True

        # Fix: addedby -> added_by
        if 'addedby' in map_obj:
            if 'added_by' not in map_obj:
                map_obj['added_by'] = map_obj['addedby']
            del map_obj['addedby']
            changed = True

        # Ensure required fields
        if 'added_by' not in map_obj:
            map_obj['added_by'] = 'system'
            changed = True

        if changed:
            fixed_count += 1

    if fixed_count > 0:
        data_manager._maps = maps
        await data_manager._save_maps()
        print(f"✅ Fixed {fixed_count} maps")
    else:
        print("✅ Maps data already clean")


async def migrate_matches_data():
    """Fix matches.json structural issues"""
    print("\n🔧 MIGRATING MATCHES DATA...")

    matches = await data_manager.get_matches()
    fixed_count = 0

    for match in matches:
        changed = False

        # Fix: 'map' (string) -> 'maps' (array)
        if 'map' in match and 'maps' not in match:
            map_value = match['map']
            if map_value:
                match['maps'] = [map_value] if isinstance(map_value, str) else map_value
            else:
                match['maps'] = []
            del match['map']
            changed = True

        # Ensure 'maps' is always an array
        if 'maps' in match and isinstance(match['maps'], str):
            match['maps'] = [match['maps']]
            changed = True

        # Ensure required fields
        if 'maps' not in match:
            match['maps'] = []
            changed = True

        if changed:
            fixed_count += 1

    if fixed_count > 0:
        data_manager._matches = matches
        await data_manager._save_matches()
        print(f"✅ Fixed {fixed_count} matches")
    else:
        print("✅ Matches data already clean")


async def main():
    """Run all migrations"""
    print("=" * 60)
    print("🚀 STARTING DATA MIGRATION")
    print("=" * 60)

    try:
        # Initialize DataManager
        await data_manager.initialize()

        # Run migrations
        await migrate_teams_data()
        await migrate_maps_data()
        await migrate_matches_data()

        print("\n" + "=" * 60)
        print("✅ MIGRATION COMPLETE!")
        print("=" * 60)
        print("\nYour data is now normalized and protected!")
        print("You can now safely delete this migrate_data.py file.")

    except Exception as e:
        print(f"\n❌ MIGRATION FAILED: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
