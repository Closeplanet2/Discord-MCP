# Discord D&D MCP

A local stdio MCP server that lets Codex read and manage messages in configured Discord servers. Codex starts `server.py` when it connects. A separate `changelog_bot.py` process listens for message activity and posts to each server's private `#changelog` channel.

## Setup

1. Create a Discord bot, invite it to each server, and enable **Message Content Intent** in the Discord Developer Portal. In the portal's **OAuth2 → URL Generator**, select the `bot` scope and the permissions the bot needs, then use the generated invite URL for each server.
2. Put `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`, and `DISCORD_CHANGELOG_CHANNEL_ID` in `.env` for one server. For several servers, use comma-separated `DISCORD_GUILD_IDS` and a `DISCORD_CHANGELOG_CHANNEL_IDS` mapping. Never commit `.env`.
3. Install Python 3.11+ and run `python -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
4. Register the stdio server with Codex, using `dotenv.exe -f <absolute .env path> run -- <absolute python.exe path> <absolute server.py path>` as the command and arguments. Restart Codex or start a new chat after changing the tool catalog.

The current local Codex configuration already has a `discord_dnd` entry pointing at this project. The MCP Inspector is optional for testing and is not part of the connection.

### Adding another server

Invite the same bot to the new Discord server. Create a private text channel named `changelog` there and give the bot **View Channel**, **Send Messages**, and **Read Message History**. Deny `@everyone` access if the log will include private message text. Add both server IDs and both log channel IDs to `.env`:

```dotenv
DISCORD_GUILD_IDS=FIRST_GUILD_ID,SECOND_GUILD_ID
DISCORD_CHANGELOG_CHANNEL_IDS=FIRST_GUILD_ID:FIRST_CHANGELOG_CHANNEL_ID,SECOND_GUILD_ID:SECOND_CHANGELOG_CHANNEL_ID
```

Keep the existing `DISCORD_BOT_TOKEN`. The plural variables take precedence over the single-server variables. Restart the listener and Codex's MCP connection after changing `.env`. For more servers, append another ID and another `guild:channel` pair. Every configured server needs its own changelog channel; the listener refuses to start if one is missing.

## Changelog listener

Each private `#changelog` channel should be readable by that server's administrators and the bot. The listener logs new messages, text edits, attachment changes, pins, deletes, bulk deletes, and reaction changes from channels the bot can access. Entries stay in their source server, link to the source message, and include up to 500 characters of text. Changelog entries themselves are excluded to prevent a loop. Mentions and link previews are disabled in log posts.

Run the listener separately from the MCP server, and keep it running:

```powershell
cd G:\Closeplanet2\Discord-MCP
.\.venv\Scripts\python.exe changelog_bot.py
```

The listener receives events only while connected. Discord does not supply the old content of an uncached edit or deleted message, so those entries may say the previous text is unavailable. It does not backfill events missed while offline. Give the bot **View Channel**, **Read Message History**, and **Send Messages** in channels you want covered, and enable **Message Content Intent** in the Developer Portal. Run it via Task Scheduler or a service if it must survive a reboot.

## Tools

Read: `discord_status`, `list_guilds`, `message_permissions`, `list_channels`, `list_forum_threads`, `search_messages`, `channel_history`, `get_message`, `list_reactions`, `list_pins`.

Write: `send_message` (including replies and embeds), `edit_message`, `delete_message`, `bulk_delete_messages`, `crosspost_message`, `add_reaction`, `remove_reaction`, `clear_reactions`, `pin_message`, `unpin_message`.

Use `list_guilds` to see configured servers. Pass `guild_id` to `list_channels` and guild-wide `search_messages` when multiple servers are configured; searches limited to a `channel_id` infer its server. Other tools infer the server from the channel ID. All message tools check that the channel or thread belongs to a configured server. Discord then enforces the bot's channel permissions. Message content can only be edited by its author; deleting other users' messages and clearing their reactions require **Manage Messages**. Posting in threads requires **Send Messages in Threads**. Pins require **Pin Messages**. `message_permissions(channel_id)` reports the bot's effective permissions in a channel.

Mentions and reply pings are disabled by default when sending or editing. Set `allow_mentions=true` only when notifications are intended. Bulk deletion is restricted by Discord to 2–100 messages no older than 14 days. Forum parents hold posts as threads: call `list_forum_threads`, then use a returned thread ID with message tools.

`search_messages` searches accessible messages locally because Discord's guild search endpoint returned 403 for this bot. It is bounded and reports `incomplete=true` when it stops before covering everything; narrow by `channel_id` or increase its scan limits for deeper searches.

## Test

Run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. The tests mock all mutating Discord requests and do not post to the server.
