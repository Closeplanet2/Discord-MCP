"""Shared Discord server configuration for the MCP and Gateway listener."""

import os


def guild_ids() -> tuple[str, ...]:
    raw = os.getenv("DISCORD_GUILD_IDS") or os.getenv("DISCORD_GUILD_ID", "")
    ids = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not ids or any(not value.isascii() or not value.isdecimal() for value in ids):
        raise ValueError("Set DISCORD_GUILD_IDS to comma-separated numeric server IDs")
    if len(set(ids)) != len(ids):
        raise ValueError("DISCORD_GUILD_IDS contains duplicate server IDs")
    return ids


def changelog_channels(allowed_guilds: tuple[str, ...]) -> dict[int, int]:
    raw = os.getenv("DISCORD_CHANGELOG_CHANNEL_IDS", "").strip()
    if raw:
        result = {}
        for pair in raw.split(","):
            parts = [part.strip() for part in pair.split(":")]
            if len(parts) != 2 or any(not part.isascii() or not part.isdecimal() for part in parts):
                raise ValueError("DISCORD_CHANGELOG_CHANNEL_IDS must use guild_id:channel_id pairs")
            guild_id, channel_id = map(int, parts)
            if guild_id in result:
                raise ValueError("Duplicate changelog guild ID")
            result[guild_id] = channel_id
    elif len(allowed_guilds) == 1 and os.getenv("DISCORD_CHANGELOG_CHANNEL_ID", "").isdecimal():
        result = {int(allowed_guilds[0]): int(os.environ["DISCORD_CHANGELOG_CHANNEL_ID"])}
    else:
        raise ValueError("Set DISCORD_CHANGELOG_CHANNEL_IDS for every configured server")
    if set(result) != {int(value) for value in allowed_guilds}:
        raise ValueError("Provide one changelog channel for each configured server")
    return result
