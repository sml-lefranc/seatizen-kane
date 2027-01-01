"""Settings read from environment variables, or from the .env file at the project root."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")  # a variable already set in the shell wins

# developer content (the Sources tab, the TODO page) is shown only with ENVIRONMENT=local
LOCAL = os.getenv("ENVIRONMENT") == "local"
