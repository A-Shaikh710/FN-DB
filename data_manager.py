import asyncio
import json
import os
from typing import Dict, List, Optional, Any
from config import (
    TEAMS_JSON_FILE, TOURNAMENTS_FILE, MAPS_FILE,
    MATCHES_FILE, PRESETSFILE, SHIPTIERSFILE,
    MAP_WEEKS_FILE, TOURNAMENT_MAPS_FILE, DOCUMENTS_FILE, MAP_VOTES_FILE)
from utils import bot_logger
from cache_manager import cache_manager
import aiofiles

# ==================== INDEX CLASSES ====================

class TeamIndex:
    """Fast O(1) lookup for teams by callsign and name"""

    def __init__(self):
        self.by_callsign = {}  # {callsign_lower: team}
        self.by_name = {}  # {name_lower: team}

    def rebuild(self, teams: List[Dict]) -> None:
        """Rebuild indexes from teams list"""
        self.by_callsign.clear()
        self.by_name.clear()
        for team in teams:
            callsign = team.get("callsign", "").lower()
            name = team.get("name", "").lower()
            if callsign:
                self.by_callsign[callsign] = team
            if name:
                self.by_name[name] = team
        bot_logger.info(f"🔍 INDEX REBUILT: {len(self.by_callsign)} teams indexed")

    def find_by_callsign(self, callsign: str) -> Optional[Dict]:
        """O(1) lookup by callsign"""
        result = self.by_callsign.get(callsign.lower())
        return result

    def find_by_name(self, name: str) -> Optional[Dict]:
        """O(1) lookup by name"""
        result = self.by_name.get(name.lower())
        return result

    def add(self, team: Dict) -> None:
        """Add team to indexes"""
        callsign = team.get("callsign", "").lower()
        name = team.get("name", "").lower()
        if callsign:
            self.by_callsign[callsign] = team
        if name:
            self.by_name[name] = team

    def remove(self, team: Dict) -> None:
        """Remove team from indexes"""
        callsign = team.get("callsign", "").lower()
        name = team.get("name", "").lower()
        if callsign and callsign in self.by_callsign:
            del self.by_callsign[callsign]
        if name and name in self.by_name:
            del self.by_name[name]

    def update(self, old_team: Dict, new_team: Dict) -> None:
        """Update team in indexes (remove old, add new)"""
        self.remove(old_team)
        self.add(new_team)


class MatchIndex:
    """Fast O(1) lookup for matches by ID and tournament"""

    def __init__(self):
        self.by_id = {}  # {match_id: match}
        self.by_tournament = {}  # {tournament: [matches]}

    def rebuild(self, matches: List[Dict]) -> None:
        """Rebuild indexes from matches list"""
        self.by_id.clear()
        self.by_tournament.clear()
        for match in matches:
            match_id = match.get("id")
            tournament = match.get("tournament", "").lower()
            if match_id:
                self.by_id[match_id] = match
            if tournament:
                if tournament not in self.by_tournament:
                    self.by_tournament[tournament] = []
                self.by_tournament[tournament].append(match)
        bot_logger.info(f"🔍 Match index rebuilt: {len(self.by_id)} matches")

    def find_by_id(self, match_id: int) -> Optional[Dict]:
        """O(1) lookup by match ID"""
        return self.by_id.get(match_id)

    def find_by_tournament(self, tournament: str) -> List[Dict]:
        """Get all matches for a tournament"""
        return self.by_tournament.get(tournament.lower(), [])

    def add(self, match: Dict) -> None:
        """Add match to indexes"""
        match_id = match.get("id")
        tournament = match.get("tournament", "").lower()
        if match_id:
            self.by_id[match_id] = match
        if tournament:
            if tournament not in self.by_tournament:
                self.by_tournament[tournament] = []
            self.by_tournament[tournament].append(match)

    def remove(self, match: Dict) -> None:
        """Remove match from indexes"""
        match_id = match.get("id")
        tournament = match.get("tournament", "").lower()
        if match_id and match_id in self.by_id:
            del self.by_id[match_id]
        if tournament and tournament in self.by_tournament:
            self.by_tournament[tournament] = [
                m for m in self.by_tournament[tournament]
                if m.get("id") != match_id
            ]


class MapWeekIndex:
    """Fast lookup for map weeks by tournament"""

    def __init__(self):
        self.by_tournament = {}  # {tournament: data}

    def rebuild(self, map_weeks: List[Dict]) -> None:
        """Rebuild indexes"""
        self.by_tournament.clear()
        for entry in map_weeks:
            tournament = entry.get("tournament", "").lower()
            if tournament:
                self.by_tournament[tournament] = entry
        bot_logger.info(f"🔍 MapWeek index rebuilt: {len(self.by_tournament)} tournaments")

    def find_by_tournament(self, tournament: str) -> Optional[Dict]:
        """O(1) lookup by tournament"""
        return self.by_tournament.get(tournament.lower())


class DataManager:
    """
    Single source of truth for all bot data.
    Prevents race conditions and data corruption through asyncio locks.
    """

    def __init__(self):
        self._lock = asyncio.Lock()

        # Core data
        self._teams = []
        self._tournaments = []
        self._maps = []

        # Extended data (Phase 3)
        self._matches = []
        self._presets = []
        self._ship_tiers = []
        self._map_weeks = []
        self._tournament_maps = []
        self._documents = []
        self._votes = {}

        # Indexes
        self._team_index = TeamIndex()
        self._match_index = MatchIndex()
        self._map_week_index = MapWeekIndex()

        self._initialized = False

    async def initialize(self):
        """Load all data on startup - MUST be called in on_ready()"""
        if self._initialized:
            bot_logger.warning("DataManager already initialized, skipping")
            return

        try:
            bot_logger.info("🔄 Initializing DataManager...")
            await self._load_all_data()
            self._initialized = True
            bot_logger.info("✅ DataManager initialized successfully")
        except Exception as e:
            bot_logger.error(f"❌ Failed to initialize DataManager: {e}", exc_info=True)
            raise

    async def _load_all_data(self):
        """Load all data files - protected by lock"""
        async with self._lock:
            # Core data
            self._teams = await self._load_json_safe(TEAMS_JSON_FILE, [])
            self._tournaments = await self._load_json_safe(TOURNAMENTS_FILE, [])
            self._maps = await self._load_json_safe(MAPS_FILE, [])

            # Extended data (Phase 3)
            self._matches = await self._load_json_safe(MATCHES_FILE, [])
            self._presets = await self._load_json_safe(PRESETSFILE, {})
            self._ship_tiers = await self._load_json_safe(SHIPTIERSFILE, {})
            self._map_weeks = await self._load_json_safe(MAP_WEEKS_FILE, [])
            self._tournament_maps = await self._load_json_safe(TOURNAMENT_MAPS_FILE, [])
            self._documents = await self._load_json_safe(DOCUMENTS_FILE, [])
            self._votes = await self._load_json_safe(MAP_VOTES_FILE, {})

            # Rebuild indexes
            self._team_index.rebuild(self._teams)
            self._match_index.rebuild(self._matches)
            self._map_week_index.rebuild(self._map_weeks)

            bot_logger.info(
                f"📊 Loaded: {len(self._teams)} teams, "
                f"{len(self._tournaments)} tournaments, "
                f"{len(self._maps)} maps, "
                f"{len(self._matches)} matches, "
                f"{len(self._documents)} documents")

    @staticmethod
    async def _load_json_safe(file_path: str, default: Any = None) -> Any:
        """Safely load JSON with error handling - ASYNC"""
        try:
            if not os.path.exists(file_path):
                bot_logger.info(f"File not found: {file_path}, creating empty")
                return default if default is not None else {}

            # ✅ Use aiofiles for non-blocking read
            async with aiofiles.open(file_path, 'r', encoding='utf-8') as f:
                content = await f.read()

            content = content.strip()
            if not content:
                return default if default is not None else {}

            return json.loads(content)

        except (json.JSONDecodeError, IOError) as e:
            bot_logger.error(f"Failed to load {file_path}: {e}")
            return default if default is not None else {}

    @staticmethod
    async def _save_json_safe(file_path: str, data: Any) -> None:
        """Safely save JSON with error handling - ASYNC + ATOMIC"""
        try:
            # Convert to JSON string first
            json_data = json.dumps(data, indent=4, ensure_ascii=False)

            # Atomic write: write to temp file first, then rename
            temp_file = file_path + '.tmp'

            # Write to temp file (async, non-blocking)
            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            # Atomic rename (instant, prevents corruption)
            os.replace(temp_file, file_path)

        except IOError as e:
            bot_logger.error(f"Failed to save to {file_path}: {e}", exc_info=True)
            raise

    # ============================================================
    # DOCUMENTS OPERATIONS (✅ FIXED)
    # ============================================================

    async def get_documents(self) -> list:
        """Get all documents"""
        async with self._lock:
            return self._documents.copy()

    async def _save_documents_file(self):
        """Save documents to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._documents, indent=4, ensure_ascii=False)
            temp_file = DOCUMENTS_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, DOCUMENTS_FILE)
            bot_logger.info(f"💾 Saved {len(self._documents)} documents to file")
        except IOError as e:
            bot_logger.error(f"Failed to save documents: {e}", exc_info=True)

    async def add_document(self, document: dict) -> None:
        """Add a new document"""
        async with self._lock:
            self._documents.append(document)
            await self._save_documents_file()  # ✅ FIXED: Now saves to file!
            bot_logger.info(f"Added document: {document.get('tournament')} - {document.get('language')}")

    async def update_document(self, tournament: str, language: str, updated_data: dict) -> bool:
        """Update an existing document"""
        async with self._lock:
            for i, doc in enumerate(self._documents):
                if (doc.get("tournament", "").upper() == tournament.upper() and 
                    doc.get("language", "").lower() == language.lower()):
                    self._documents[i].update(updated_data)
                    await self._save_documents_file()  # ✅ FIXED: Now saves to file!
                    bot_logger.info(f"Updated document: {tournament} - {language}")
                    return True
            return False

    async def delete_document(self, tournament: str, language: str) -> bool:
        """Delete a document"""
        async with self._lock:
            original_len = len(self._documents)
            self._documents = [
                d for d in self._documents
                if not (d.get("tournament", "").upper() == tournament.upper() and 
                       d.get("language", "").lower() == language.lower())
            ]
            if len(self._documents) < original_len:
                await self._save_documents_file()  # ✅ FIXED: Now saves to file!
                bot_logger.info(f"Deleted document: {tournament} - {language}")
                return True
            return False

    async def save_documents(self, documents_data: list) -> None:
        """Save documents data (for bulk operations)"""
        async with self._lock:
            self._documents = documents_data
            await self._save_documents_file()  # ✅ FIXED: Now saves to file!
            bot_logger.info(f"Saved {len(documents_data)} documents")

    # ==================== TEAMS OPERATIONS ====================

    async def get_teams(self) -> List[Dict]:
        """Get all teams (read-only copy) - CACHED for performance"""
        # ✅ Check cache first (no lock needed for cache check)
        cached = cache_manager.get('teams')
        if cached is not None:
            return cached

        # ✅ Cache miss - get from data with lock
        async with self._lock:
            result = self._teams.copy()

        # ✅ Store in cache for 5 minutes
        cache_manager.set('teams', result, ttl=300)
        return result

    async def add_team(self, team: Dict) -> bool:
        """Add new team with duplicate check - O(1) using index"""
        async with self._lock:
            # ✅ Use index for O(1) duplicate check
            if self._team_index.find_by_callsign(team.get("callsign", "")):
                bot_logger.warning(f"Duplicate callsign: {team.get('callsign')}")
                return False

            if self._team_index.find_by_name(team.get("name", "")):
                bot_logger.warning(f"Duplicate name: {team.get('name')}")
                return False

            self._teams.append(team)
            self._team_index.add(team)  # ✅ Update index
            await self._save_teams()
            bot_logger.info(f"✅ Added team: {team.get('callsign')}")
            cache_manager.invalidate('teams')
            return True

    async def update_team(self, callsign: str, updated_data: Dict) -> bool:
        """Update existing team"""
        async with self._lock:
            for i, team in enumerate(self._teams):
                if team.get("callsign", "").lower() == callsign.lower():
                    old_team = team.copy()  # ✅ Save old data
                    self._teams[i].update(updated_data)
                    self._team_index.update(old_team, self._teams[i])  # ✅ Update index
                    await self._save_teams()
                    bot_logger.info(f"✅ Updated team: {callsign}")
                    cache_manager.invalidate('teams')
                    return True
            return False

    async def delete_team(self, callsign: str) -> bool:
        """Delete team"""
        async with self._lock:
            # ✅ Find team to delete
            team_to_delete = self._team_index.find_by_callsign(callsign)
            if not team_to_delete:
                return False

            # Remove from list
            self._teams = [t for t in self._teams 
                          if t.get("callsign", "").lower() != callsign.lower()]

            # ✅ Remove from index
            self._team_index.remove(team_to_delete)
            await self._save_teams()
            bot_logger.info(f"✅ Deleted team: {callsign}")
            cache_manager.invalidate('teams')
            return True

    async def find_team(self, **kwargs) -> Optional[Dict]:
        """Find team by callsign or name - O(1) using index"""
        async with self._lock:
            if "callsign" in kwargs:
                team = self._team_index.find_by_callsign(kwargs["callsign"])
                return team.copy() if team else None

            if "name" in kwargs:
                team = self._team_index.find_by_name(kwargs["name"])
                return team.copy() if team else None

            return None

    async def _save_teams(self):
        """Save teams to JSON - MUST be called with lock held - ASYNC + ATOMIC"""
        try:
            # ✅ Convert to JSON string first (CPU-bound)
            json_data = json.dumps(self._teams, indent=4, ensure_ascii=False)

            # ✅ Atomic write: write to temp file first, then rename
            temp_file = TEAMS_JSON_FILE + '.tmp'

            # Write to temp file (async, non-blocking)
            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            # Atomic rename (instant, prevents corruption)
            os.replace(temp_file, TEAMS_JSON_FILE)

        except IOError as e:
            bot_logger.error(f"Failed to save teams: {e}", exc_info=True)

    # ==================== TOURNAMENTS OPERATIONS ====================

    async def get_tournaments(self) -> List[Dict]:
        """Get all tournaments - CACHED"""
        cached = cache_manager.get('tournaments')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._tournaments.copy()

        cache_manager.set('tournaments', result, ttl=300)
        return result

    async def add_tournament(self, tournament: Dict) -> bool:
        """Add new tournament with duplicate check"""
        async with self._lock:
            short_name = tournament.get("short_name", "").upper()

            for existing in self._tournaments:
                if existing.get("short_name", "").upper() == short_name:
                    return False

            self._tournaments.append(tournament)
            await self._save_tournaments()
            bot_logger.info(f"✅ Added tournament: {short_name}")
            cache_manager.invalidate('tournaments')
            return True

    async def update_tournament(self, short_name: str, updated_data: Dict) -> bool:
        """Update existing tournament"""
        async with self._lock:
            for i, tournament in enumerate(self._tournaments):
                if tournament.get("short_name", "").upper() == short_name.upper():
                    self._tournaments[i].update(updated_data)
                    await self._save_tournaments()
                    bot_logger.info(f"✅ Updated tournament: {short_name}")
                    cache_manager.invalidate('tournaments')
                    return True
            return False

    async def delete_tournament(self, short_name: str) -> bool:
        """Delete tournament"""
        async with self._lock:
            original_len = len(self._tournaments)
            self._tournaments = [t for t in self._tournaments 
                                if t.get("short_name", "").upper() != short_name.upper()]

            if len(self._tournaments) < original_len:
                await self._save_tournaments()
                bot_logger.info(f"✅ Deleted tournament: {short_name}")
                cache_manager.invalidate('tournaments')
                return True
            return False

    async def find_tournament(self, short_name: str) -> Optional[Dict]:
        """Find tournament by short name"""
        async with self._lock:
            for tournament in self._tournaments:
                if tournament.get("short_name", "").upper() == short_name.upper():
                    return tournament.copy()
            return None

    async def _save_tournaments(self):
        """Save tournaments to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._tournaments, indent=4, ensure_ascii=False)
            temp_file = TOURNAMENTS_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, TOURNAMENTS_FILE)

        except IOError as e:
            bot_logger.error(f"Failed to save tournaments: {e}", exc_info=True)

    # ==================== MAPS OPERATIONS ====================

    async def get_maps(self) -> List[Dict]:
        """Get all maps - CACHED"""
        cached = cache_manager.get('maps')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._maps.copy()

        cache_manager.set('maps', result, ttl=300)
        return result

    async def add_map(self, map_data: Dict) -> bool:
        """Add new map with duplicate check"""
        async with self._lock:
            name_lower = map_data.get("name", "").lower()

            for existing in self._maps:
                if existing.get("name", "").lower() == name_lower:
                    return False

            self._maps.append(map_data)
            await self._save_maps()
            bot_logger.info(f"✅ Added map: {map_data.get('name')}")
            cache_manager.invalidate('maps')
            return True

    async def delete_map(self, name: str) -> bool:
        """Delete map"""
        async with self._lock:
            original_len = len(self._maps)
            self._maps = [m for m in self._maps 
                         if m.get("name", "").lower() != name.lower()]

            if len(self._maps) < original_len:
                await self._save_maps()
                bot_logger.info(f"✅ Deleted map: {name}")
                cache_manager.invalidate('maps')
                return True
            return False

    async def update_map(self, old_name: str, updated_data: Dict) -> bool:
        """Update an existing map"""
        async with self.lock:
            for i, map_obj in enumerate(self.maps):
                if map_obj.get('name', '').lower() == old_name.lower():
                    # Preserve ID and addedby
                    if 'id' not in updated_data:
                        updated_data['id'] = map_obj.get('id')
                    if 'addedby' not in updated_data:
                        updated_data['addedby'] = map_obj.get('addedby')

                    self.maps[i].update(updated_data)
                    await self.savemaps()
                    bot_logger.info(f"Updated map: {old_name}")
                    cache_manager.invalidate('maps')
                    return True
            return False

    async def _save_maps(self):
        """Save maps to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._maps, indent=4, ensure_ascii=False)
            temp_file = MAPS_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, MAPS_FILE)

        except IOError as e:
            bot_logger.error(f"Failed to save maps: {e}", exc_info=True)

    # ==================== VOTES OPERATIONS ====================

    async def get_votes(self) -> dict:
        """Get all map votes"""
        async with self._lock:
            return self._votes.copy()

    async def save_votes(self, votes: dict) -> None:
        """Save map votes - ASYNC + ATOMIC"""
        async with self._lock:
            self._votes = votes
            await self._save_json_safe(MAP_VOTES_FILE, self._votes)
            bot_logger.info("✅ Saved map votes")

    # ==================== MATCHES ====================

    async def get_matches(self) -> List[Dict]:
        """Get all matches - CACHED"""
        cached = cache_manager.get('matches')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._matches.copy()

        cache_manager.set('matches', result, ttl=300)
        return result

    async def find_match(self, match_id: int) -> Optional[Dict]:
        """Find match by ID - O(1) using index"""
        async with self._lock:
            match = self._match_index.find_by_id(match_id)
            return match.copy() if match else None

    async def find_matches_by_tournament(self, tournament: str) -> List[Dict]:
        """Get all matches for a tournament - O(1)"""
        async with self._lock:
            matches = self._match_index.find_by_tournament(tournament)
            return [m.copy() for m in matches]

    async def add_match(self, match: Dict) -> bool:
        """Add new match"""
        async with self._lock:
            # Auto-assign ID if not present
            if "id" not in match:
                max_id = max([m.get("id", 0) for m in self._matches], default=0)
                match["id"] = max_id + 1

            self._matches.append(match)
            self._match_index.add(match)
            await self._save_matches()
            bot_logger.info(f"✅ Added match ID {match['id']}")
            cache_manager.invalidate('matches')
            return True

    async def update_match(self, match_id: int, updated_data: Dict) -> bool:
        """Update existing match"""
        async with self._lock:
            for i, match in enumerate(self._matches):
                if match.get("id") == match_id:
                    old_match = match.copy()
                    self._matches[i].update(updated_data)
                    # Note: match_index update not needed if ID doesn't change
                    await self._save_matches()
                    bot_logger.info(f"✅ Updated match ID {match_id}")
                    cache_manager.invalidate('matches')
                    return True
            return False

    async def delete_match(self, match_id: int) -> bool:
        """Delete match"""
        async with self._lock:
            match_to_delete = self._match_index.find_by_id(match_id)
            if not match_to_delete:
                return False

            self._matches = [m for m in self._matches if m.get("id") != match_id]
            self._match_index.remove(match_to_delete)
            await self._save_matches()
            bot_logger.info(f"✅ Deleted match ID {match_id}")
            cache_manager.invalidate('matches')
            return True

    async def _save_matches(self):
        """Save matches to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._matches, indent=4, ensure_ascii=False)
            temp_file = MATCHES_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, MATCHES_FILE)
            bot_logger.info(f"💾 Saved {len(self._matches)} matches")

        except IOError as e:
            bot_logger.error(f"Failed to save matches: {e}", exc_info=True)

    # ==================== PRESETS ====================

    async def get_presets(self) -> Dict:
        """Get all presets - CACHED"""
        cached = cache_manager.get('presets')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._presets.copy() if isinstance(self._presets, dict) else {}

        cache_manager.set('presets', result, ttl=300)
        return result

    async def save_presets(self, presets: Dict) -> bool:
        """Save presets"""
        async with self._lock:
            self._presets = presets
            await self._save_presets()
            cache_manager.invalidate('presets')
            return True

    async def _save_presets(self):
        """Save presets to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._presets, indent=4, ensure_ascii=False)
            temp_file = PRESETSFILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, PRESETSFILE)

        except IOError as e:
            bot_logger.error(f"Failed to save presets: {e}", exc_info=True)

    # ==================== SHIP TIERS ====================

    async def get_ship_tiers(self) -> Dict:
        """Get ship tiers - CACHED (rarely changes)"""
        cached = cache_manager.get('ship_tiers')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._ship_tiers.copy() if isinstance(self._ship_tiers, dict) else {}

        cache_manager.set('ship_tiers', result, ttl=600)  # 10 min cache (rarely changes)
        return result

    async def save_ship_tiers(self, ship_tiers: Dict) -> bool:
        """Save ship tiers"""
        async with self._lock:
            self._ship_tiers = ship_tiers
            await self._save_ship_tiers()
            cache_manager.invalidate('ship_tiers')
            return True

    async def _save_ship_tiers(self):
        """Save ship tiers to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._ship_tiers, indent=4, ensure_ascii=False)
            temp_file = SHIPTIERSFILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, SHIPTIERSFILE)

        except IOError as e:
            bot_logger.error(f"Failed to save ship tiers: {e}", exc_info=True)

    # ==================== MAP WEEKS ====================

    async def get_map_weeks(self) -> List[Dict]:
        """Get all map weeks - CACHED"""
        cached = cache_manager.get('map_weeks')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._map_weeks.copy()

        cache_manager.set('map_weeks', result, ttl=300)
        return result

    async def find_map_weeks_by_tournament(self, tournament: str) -> Optional[Dict]:
        """Find map weeks for tournament - O(1)"""
        async with self._lock:
            result = self._map_week_index.find_by_tournament(tournament)
            return result.copy() if result else None

    async def save_map_weeks(self, map_weeks: List[Dict]) -> bool:
        """Save map weeks"""
        async with self._lock:
            self._map_weeks = map_weeks
            self._map_week_index.rebuild(map_weeks)
            await self._save_map_weeks()
            cache_manager.invalidate('map_weeks')
            return True

    async def _save_map_weeks(self):
        """Save map weeks to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._map_weeks, indent=4, ensure_ascii=False)
            temp_file = MAP_WEEKS_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, MAP_WEEKS_FILE)

        except IOError as e:
            bot_logger.error(f"Failed to save map weeks: {e}", exc_info=True)

    # ==================== TOURNAMENT MAPS ====================

    async def get_tournament_maps(self) -> List[Dict]:
        """Get all tournament maps - CACHED"""
        cached = cache_manager.get('tournament_maps')
        if cached is not None:
            return cached

        async with self._lock:
            result = self._tournament_maps.copy()

        cache_manager.set('tournament_maps', result, ttl=300)
        return result

    async def save_tournament_maps(self, tournament_maps: List[Dict]) -> bool:
        """Save tournament maps"""
        async with self._lock:
            self._tournament_maps = tournament_maps
            await self._save_tournament_maps()
            cache_manager.invalidate('tournament_maps')
            return True

    async def _save_tournament_maps(self):
        """Save tournament maps to JSON - ASYNC + ATOMIC"""
        try:
            json_data = json.dumps(self._tournament_maps, indent=4, ensure_ascii=False)
            temp_file = TOURNAMENT_MAPS_FILE + '.tmp'

            async with aiofiles.open(temp_file, 'w', encoding='utf-8') as f:
                await f.write(json_data)

            os.replace(temp_file, TOURNAMENT_MAPS_FILE)

        except IOError as e:
            bot_logger.error(f"Failed to save tournament maps: {e}", exc_info=True)

    # ==================== UTILITY METHODS ====================

    async def save_all(self):
        """Force save all data - use for graceful shutdown"""
        async with self._lock:
            await self._save_teams()
            await self._save_tournaments()
            await self._save_maps()
            await self._save_matches()
            await self._save_presets()
            await self._save_ship_tiers()
            await self._save_map_weeks()
            await self._save_tournament_maps()
            await self._save_documents_file()  # ✅ FIXED: Use new method
            bot_logger.info("✅ All data saved successfully")


# Global instance
data_manager = DataManager()