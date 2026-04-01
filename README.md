# Cursor Slack Bridge

A local service that bridges Slack DMs and @mentions to your **local Cursor CLI agent**. You get the full power of Cursor — MCP servers, skills, AWS access, your entire codebase — triggered from Slack.

## How It Works

1. You DM the bot or @mention it in a channel thread
2. The bot reads thread context (for multi-turn conversations)
3. It runs `cursor agent -p` locally with your prompt
4. The agent has full access to your local environment: MCP, AWS, Ruby, everything
5. Results are posted back to the Slack thread

Each person runs their own instance — no shared server needed.

## Prerequisites

- macOS
- Python 3.10+
- [Cursor CLI](https://cursor.com/docs/cli/installation) installed (`curl https://cursor.com/install -fsSL | bash`)
- A Cursor account with CLI auth (`cursor auth login` or set `CURSOR_API_KEY`)

## Quick Start

```bash
# 1. Clone the repo
git clone <repo-url>
cd cursor-slack-bridge

# 2. Install the Cursor CLI agent (if not already installed)
curl https://cursor.com/install -fsSL | bash
agent login

# 3. Create your Slack App (see below)

# 4. Configure
cp .env.example .env
# Edit .env with your Slack tokens, workspace path, and Slack user ID

# 5. Install and start
./setup.sh
```

The bridge will start immediately and auto-restart on login.

## Slack App Setup

You can reuse an existing Slack App (e.g. the one powering your Slack MCP) or create a new one. Either way, the app needs Socket Mode and two event subscriptions.

### Option A: Reuse your existing Slack App

If you already have a Slack App with a Bot Token:

1. Go to [api.slack.com/apps](https://api.slack.com/apps) and select your existing app
2. **Socket Mode** — enable it if not already on; copy the App-Level Token (`xapp-...`)
3. **OAuth & Permissions** — ensure these Bot Token Scopes are added:
   - `app_mentions:read`, `channels:history`, `chat:write`, `groups:history`
   - `im:history`, `im:read`, `im:write`, `users:read`
4. **Event Subscriptions** — enable events and subscribe to:
   - `message.im`, `app_mention`
5. **Reinstall the app** if you added new scopes (Slack will prompt you)

### Option B: Create a new Slack App

1. Go to [api.slack.com/apps](https://api.slack.com/apps) > **Create New App** > **From scratch**
2. Name it (e.g. `My Cursor Agent`) and select your workspace
3. **Socket Mode** — enable it, copy the App-Level Token (`xapp-...`)
4. **OAuth & Permissions** — add Bot Token Scopes:
   - `app_mentions:read`, `channels:history`, `chat:write`, `groups:history`
   - `im:history`, `im:read`, `im:write`, `users:read`
5. **Event Subscriptions** — enable and subscribe to:
   - `message.im`, `app_mention`
6. **App Home** — check "Allow users to send Slash commands and messages from the Messages tab"
7. **Slash Commands** (optional) — create a command (e.g. `/my-cursor`) for private ephemeral responses
8. **Install App** — install to workspace, copy the Bot Token (`xoxb-...`)

### Configure `.env`

```bash
SLACK_APP_TOKEN=xapp-...    # App-Level Token from Socket Mode
SLACK_BOT_TOKEN=xoxb-...    # Bot User OAuth Token
WORKSPACE_PATH=~/path/to/your/codebase
```

## Usage

### DM the bot

Send a direct message to start a task:

```
You:  Fix the linter errors in address_helper.rb
Bot:  Working on it...
Bot:  Done. Fixed 3 issues. PR: https://github.com/...
```

### Reply in a thread

Continue the conversation by replying in the same thread. The bot reads all prior messages for context:

```
You:  Run extraction for doc abc-123, field contract_date
Bot:  contract_date: 2024-03-15 (via from_mllm, gemini-2.5-flash)

You:  That's wrong, should be 2024-03-01. Debug why.
Bot:  OCR shows '03/01/2024' on page 2, but MLLM returned '03/15/2024'...
```

### @mention in a channel

Tag the bot in any channel thread:

```
Alice:  App xyz-456 failing verification on applicant_address
You:    @CursorAgent debug address extraction for app xyz-456
Bot:    Found truncated apartment number in address_helper.rb...
```

### Slash command (private)

Use your slash command in any channel — only you see the command and response:

```
/my-cursor what are my open STP tickets?
```

## Configuration

All settings are in `.env`:

| Variable | Required | Default | Description |
|---|---|---|---|
| `SLACK_APP_TOKEN` | Yes | — | App-Level Token (`xapp-...`) for Socket Mode |
| `SLACK_BOT_TOKEN` | Yes | — | Bot User OAuth Token (`xoxb-...`) |
| `CURSOR_API_KEY` | No | — | Cursor API key (alternative to `cursor auth login`) |
| `WORKSPACE_PATH` | No | `.` (current dir) | Directory where the agent runs |
| `AGENT_TIMEOUT` | No | `600` | Max seconds per agent run |
| `AGENT_MODEL` | No | — | Override the Cursor CLI model |
| `PROGRESS_INTERVAL` | No | `15` | Seconds between progress updates in Slack |
| `SLASH_COMMAND` | No | `/cursor` | Slash command name (must match your Slack App config) |
| `ALLOWED_USER_IDS` | No | — | Comma-separated Slack user IDs allowed to use the bot (empty = anyone) |

## Managing the Service

```bash
# View live logs
tail -f ~/cursor-slack-bridge/logs/stdout.log

# View errors
tail -f ~/cursor-slack-bridge/logs/stderr.log

# Stop the service
launchctl unload ~/Library/LaunchAgents/com.cursor-slack-bridge.plist

# Start the service
launchctl load ~/Library/LaunchAgents/com.cursor-slack-bridge.plist

# Restart
launchctl unload ~/Library/LaunchAgents/com.cursor-slack-bridge.plist && \
launchctl load ~/Library/LaunchAgents/com.cursor-slack-bridge.plist
```

## Architecture

```
Slack (Socket Mode) ──> Local Python Bot ──> Cursor CLI Agent
                              │                     │
                              │                     ├── MCP (Jira, Looker, GitHub)
                              │                     ├── AWS (S3, Lambda, DynamoDB)
                              │                     ├── .cursor/rules & skills
                              │                     └── Full codebase access
                              │
                              └── Posts results back to Slack thread
```

- **Socket Mode** — no public URL needed, works behind any firewall
- **Sequential queue** — one agent runs at a time to avoid workspace conflicts
- **Thread context** — multi-turn conversations use thread history as context
- **launchd** — auto-starts on login, auto-restarts on crash

## Troubleshooting

**Bot not responding:**
- Check if the service is running: `launchctl list | grep cursor-slack-bridge`
- Check logs: `tail -20 ~/cursor-slack-bridge/logs/stderr.log`

**"Cursor CLI not found":**
- Install the CLI: `curl https://cursor.com/install -fsSL | bash`
- Make sure `agent` is on your PATH

**Agent timing out:**
- Increase `AGENT_TIMEOUT` in `.env`
- Restart the service

**Slack auth errors:**
- Verify your tokens in `.env`
- Re-install the Slack App if tokens are revoked
