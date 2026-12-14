"""
Configuration management for The Handy Controller
"""

import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Configuration class for The Handy Controller.

    Values are read from the environment when the instance is created,
    so changes to the environment (or .env) are picked up by new controllers.
    """

    def __init__(self):
        # API Configuration
        # Handy API v3 (required for firmware 4.x; firmware 3.x devices must be updated to 4.x first)
        self.API_BASE_URL = os.getenv("HANDY_API_URL", "https://www.handyfeeling.com/api/handy-rest/v3")
        self.CONNECTION_KEY = os.getenv("HANDY_CONNECTION_KEY", "")
        # Application ID from https://user.handyfeeling.com, sent as the X-Api-Key header
        self.APP_ID = os.getenv("HANDY_APP_ID", "")

        # Request Configuration
        self.REQUEST_TIMEOUT = int(os.getenv("HANDY_REQUEST_TIMEOUT", "10"))
        self.MAX_RETRIES = int(os.getenv("HANDY_MAX_RETRIES", "3"))

        # Device Configuration
        self.DEVICE_ID = os.getenv("HANDY_DEVICE_ID", "")

        # Logging Configuration
        self.LOG_LEVEL = os.getenv("HANDY_LOG_LEVEL", "INFO")
        self.LOG_FILE = os.getenv("HANDY_LOG_FILE", "thehandy.log")


def get_config():
    """Get configuration instance"""
    return Config()
