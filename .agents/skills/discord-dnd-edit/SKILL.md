---
name: discord-dnd-edit
description: Add, revise, or remove D&D server messages and lore through the discord_dnd MCP when the user requests a Discord change. Applies only to the configured D&D write server, not other readable servers.
---

# Edit D&D Discord content

The configured D&D server is the only write target (`DISCORD_WRITE_GUILD_ID` in this project's `.env`). Other allowlisted servers are reference sources. Use the `discord_dnd` MCP's message tools for changes; do not use a raw Discord request to bypass its server guard. Never expose the bot token from `.env`.

Locate the target channel or forum thread with `list_channels` and `list_forum_threads`. For an update, read the current message first. For a new lore entry or format-sensitive post, inspect comparable posts in the same location and match their observed structure. Preserve existing facts and links unless the user directs a change. If the current MCP lacks a needed operation, explain the gap or extend the project when that is within the task.

Use `message_permissions` if a write fails or permission is uncertain. Keep `allow_mentions=false` unless the user wants notifications. Confirm the result with the returned message ID or URL. The separate listener posts D&D message activity to `#changelog`; do not duplicate that log manually.

Apply destructive message operations only to the target the user identified, and report any partial failure clearly. Do not write to the other allowlisted servers.
