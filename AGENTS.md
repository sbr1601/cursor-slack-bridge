# Cursor Slack Bridge — Setup Guide

This project bridges Slack to your local Cursor CLI agent. When someone opens this repo in Cursor and asks for help setting it up, walk them through these steps in order:

## Step 1: Install the Cursor CLI agent

Run: `curl https://cursor.com/install -fsSL | bash`

Then authenticate: `agent login` (opens browser for Cursor account sign-in).

## Step 2: Create a Slack App

Guide them to https://api.slack.com/apps to create a new app:

1. Create New App > From scratch. Name it something personal (e.g. "My Cursor Agent").
2. Enable **Socket Mode** — copy the App-Level Token (`xapp-...`).
3. Add **Bot Token Scopes** under OAuth & Permissions:
   - `app_mentions:read`, `channels:history`, `chat:write`, `groups:history`
   - `im:history`, `im:read`, `im:write`, `users:read`
4. Enable **Event Subscriptions** and subscribe to bot events: `message.im`, `app_mention`.
5. Under **App Home**, check "Allow users to send Slash commands and messages from the Messages tab".
6. Optionally create a **Slash Command** (e.g. `/my-cursor`) for private responses.
7. Install the app to the workspace and copy the **Bot Token** (`xoxb-...`).

## Step 3: Configure .env

Run `cp .env.example .env`, then fill in:
- `SLACK_APP_TOKEN` — the `xapp-...` token from step 2
- `SLACK_BOT_TOKEN` — the `xoxb-...` token from step 2
- `WORKSPACE_PATH` — absolute path to the codebase they want the agent to work in
- `SLASH_COMMAND` — the slash command name they registered (e.g. `/my-cursor`)
- `ALLOWED_USER_IDS` — their Slack user ID (find it by clicking their profile photo in Slack > three dots > "Copy member ID")

## Step 4: Install and start

Run `./setup.sh`. This creates a Python venv, installs dependencies, configures launchd for auto-start, and starts the bridge.

## After setup

- DM the bot to test it
- Use the slash command in any channel for private responses
- Reply in threads for multi-turn conversations
- Check logs at `logs/stderr.log` if anything goes wrong
