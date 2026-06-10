# logging_config.py
"""Production logging configuration"""

import logging


def configure_production_logging():
    """Set appropriate log levels for production"""

    # Root logger
    logging.getLogger("discord_bot").setLevel(logging.INFO)

    # Set specific modules to different levels
    # logging.getLogger("cache_manager").setLevel(logging.DEBUG)  # Uncomment to debug cache
    # logging.getLogger("data_manager").setLevel(logging.DEBUG)   # Uncomment to debug data ops
