# cache_manager.py
"""
Simple caching with TTL (Time To Live)
Dramatically speeds up repeated data access
"""

from time import time
from typing import Any, Optional
from utils import bot_logger


class CacheManager:
    """
    In-memory cache with automatic expiration.

    Example:
        cache.set('teams', teams_data, ttl=300)  # 5 minute cache
        teams = cache.get('teams')  # <1ms if cached, None if expired
    """

    def __init__(self):
        self._cache = {}  # {key: {data, timestamp, ttl}}

    def set(self, key: str, data: Any, ttl: int = 300) -> None:
        """Store data in cache with TTL."""
        import copy
        self._cache[key] = {
            'data': copy.deepcopy(data),
            'timestamp': time(),
            'ttl': ttl
        }
        bot_logger.debug(f"💾 Cached '{key}' (TTL: {ttl}s, size: {len(data) if hasattr(data, '__len__') else 'N/A'})")

    def get(self, key: str) -> Optional[Any]:
        """
        Get data from cache if not expired.

        Returns:
            Cached data if exists and not expired, None otherwise
        """
        if key not in self._cache:
            bot_logger.debug(f"❌ Cache miss: '{key}'")
            return None

        entry = self._cache[key]
        age = time() - entry['timestamp']

        # Check if expired
        if age > entry['ttl']:
            del self._cache[key]
            bot_logger.debug(f"♻️  Cache expired: '{key}' (age: {age:.0f}s)")
            return None

        bot_logger.debug(f"✨ Cache hit: '{key}' (age: {age:.1f}s / {entry['ttl']}s)")

        # Return deep copy to prevent external modifications
        import copy
        return copy.deepcopy(entry['data'])

    def invalidate(self, key: str) -> bool:
        """
        Manually invalidate cache entry.

        Call this whenever data changes (add/edit/delete).

        Returns:
            True if key was cached and removed, False otherwise
        """
        if key in self._cache:
            del self._cache[key]
            bot_logger.debug(f"🗑️  Cache invalidated: '{key}'")
            return True
        return False

    def clear(self) -> None:
        """Clear all cached data"""
        count = len(self._cache)
        self._cache.clear()
        bot_logger.info(f"💥 Cache cleared ({count} entries)")

    def stats(self) -> dict:
        """Get cache statistics"""
        total_size = 0
        for entry in self._cache.values():
            data = entry['data']
            if hasattr(data, '__len__'):
                total_size += len(data)

        return {
            'cached_keys': list(self._cache.keys()),
            'cache_size': len(self._cache),
            'total_items': total_size,
            'memory_estimate_kb': sum(
                len(str(v['data'])) for v in self._cache.values()
            ) // 1024
        }


# Global instance
cache_manager = CacheManager()