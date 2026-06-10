# error_handler.py
"""
Centralized error handling and recovery
Provides user-friendly error messages and logging
"""

import discord
from discord import Interaction
from utils import bot_logger
from typing import Optional, Callable, Any


class ErrorHandler:
    """Handles errors gracefully and provides user feedback"""

    @staticmethod
    async def send_error(
            interaction: Interaction,
            error_msg: str,
            title: str = "❌ Error",
            ephemeral: bool = True,
            log_error: bool = True
    ) -> None:
        """Send formatted error to user"""

        if log_error:
            bot_logger.error(f"{title}: {error_msg}")

        embed = discord.Embed(
            title=title,
            description=error_msg,
            color=discord.Color.red()
        )

        try:
            # Try to respond to interaction
            if interaction.response.is_done():
                # If already responded, use followup
                await interaction.followup.send(embed=embed, ephemeral=ephemeral)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=ephemeral)
        except Exception as e:
            bot_logger.error(f"Failed to send error message: {e}")

    @staticmethod
    async def send_success(
            interaction: Interaction,
            message: str,
            title: str = "✅ Success",
            ephemeral: bool = True
    ) -> None:
        """Send success message to user"""

        embed = discord.Embed(
            title=title,
            description=message,
            color=discord.Color.green()
        )

        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=ephemeral)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=ephemeral)
        except Exception as e:
            bot_logger.error(f"Failed to send success message: {e}")

    @staticmethod
    async def handle_callback_error(
            interaction: Interaction,
            callback_name: str,
            error: Exception,
            user_msg: str = "An error occurred while processing your request."
    ) -> None:
        """Handle errors in button/select callbacks"""

        bot_logger.error(
            f"Error in callback '{callback_name}' for user {interaction.user.id}: {error}",
            exc_info=True
        )

        await ErrorHandler.send_error(
            interaction,
            user_msg,
            log_error=False  # Already logged above
        )


error_handler = ErrorHandler()