import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

SLACK_APP_TOKEN = os.environ["SLACK_APP_TOKEN"]
SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
CURSOR_API_KEY = os.environ.get("CURSOR_API_KEY", "")

WORKSPACE_PATH = os.path.expanduser(
    os.environ.get("WORKSPACE_PATH", ".")
)

AGENT_TIMEOUT = int(os.environ.get("AGENT_TIMEOUT", "600"))
AGENT_MODEL = os.environ.get("AGENT_MODEL", "")
PROGRESS_INTERVAL = int(os.environ.get("PROGRESS_INTERVAL", "15"))

# Comma-separated Slack user IDs allowed to use the bot. Empty = anyone can use it.
SLASH_COMMAND = os.environ.get("SLASH_COMMAND", "/cursor")

ALLOWED_USER_IDS = set(
    uid.strip()
    for uid in os.environ.get("ALLOWED_USER_IDS", "").split(",")
    if uid.strip()
)
