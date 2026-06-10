# form_manager.py
"""
Manages temporary form data with automatic cleanup
Prevents memory leaks from abandoned forms
"""

import asyncio
from time import time
from typing import Dict, Optional
from utils import bot_logger


class FormManager:
    """
    Manages multi-step form data with timeout cleanup.
    Automatically deletes form data after 30 minutes of inactivity.
    """

    def __init__(self, cleanup_interval: int = 300, timeout: int = 1800):
        """
        Args:
            cleanup_interval: Check for expired forms every N seconds (default 5 min)
            timeout: Delete form data after N seconds of inactivity (default 30 min)
        """
        self.forms = {}  # {user_id: {data, timestamp}}
        self.cleanup_interval = cleanup_interval
        self.timeout = timeout
        self._cleanup_task = None

    def start_cleanup(self):
        """Start the cleanup task - call in on_ready()"""
        if self._cleanup_task is not None:
            bot_logger.info("Form cleanup task already running")
            return

        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        bot_logger.info("✅ Form cleanup task started")

    async def _cleanup_loop(self):
        """Periodically clean up stale forms"""
        while True:
            try:
                await asyncio.sleep(self.cleanup_interval)
                await self._remove_stale_forms()
            except asyncio.CancelledError:
                bot_logger.info("Form cleanup task cancelled")
                break
            except Exception as e:
                bot_logger.error(f"Error in form cleanup: {e}", exc_info=True)

    async def _remove_stale_forms(self):
        """Delete forms older than timeout"""
        current_time = time()
        expired_users = []

        for user_id, entry in self.forms.items():
            age = current_time - entry["timestamp"]
            if age > self.timeout:
                expired_users.append(user_id)
                bot_logger.info(f"🗑️  Cleaned up form data for user {user_id} "
                                f"(age: {age:.0f}s)")

        for user_id in expired_users:
            del self.forms[user_id]

        if expired_users:
            bot_logger.info(f"Cleaned up {len(expired_users)} expired forms")

    def start_form(self, user_id: int, data: Dict) -> None:
        """Start a new form and store its data"""
        self.forms[user_id] = {
            "data": data,
            "timestamp": time()
        }
        bot_logger.debug(f"📝 Form started for user {user_id}")

    def get_form(self, user_id: int) -> Optional[Dict]:
        """Retrieve form data"""
        if user_id not in self.forms:
            return None

        entry = self.forms[user_id]
        # Update timestamp on access (sliding window)
        entry["timestamp"] = time()
        return entry["data"].copy()

    def update_form(self, user_id: int, data: Dict) -> bool:
        """Update existing form data"""
        if user_id not in self.forms:
            return False

        self.forms[user_id]["data"].update(data)
        self.forms[user_id]["timestamp"] = time()
        return True

    def complete_form(self, user_id: int) -> Optional[Dict]:
        """Get and remove form data (after successful completion)"""
        if user_id not in self.forms:
            return None

        data = self.forms[user_id]["data"].copy()
        del self.forms[user_id]
        bot_logger.debug(f"✅ Form completed and removed for user {user_id}")
        return data

    def cancel_form(self, user_id: int) -> bool:
        """Cancel and remove a form"""
        if user_id not in self.forms:
            return False

        del self.forms[user_id]
        bot_logger.debug(f"❌ Form cancelled for user {user_id}")
        return True

    def get_stats(self) -> Dict:
        """Get form manager statistics"""
        return {
            "active_forms": len(self.forms),
            "user_ids": list(self.forms.keys()),
            "memory_estimate_kb": (len(self.forms) * 1) // 1024  # Rough estimate
        }

    async def shutdown(self):
        """Clean up on bot shutdown"""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

        bot_logger.info(f"FormManager shutdown: {len(self.forms)} forms cleared")
        self.forms.clear()


# Global instance
form_manager = FormManager()
