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


def write_guild_id(allowed_guilds: tuple[str, ...]) -> str:
    value = os.getenv("DISCORD_WRITE_GUILD_ID") or os.getenv("DISCORD_GUILD_ID", "")
    if value not in allowed_guilds:
        raise ValueError("Set DISCORD_WRITE_GUILD_ID to the D&D server ID in DISCORD_GUILD_IDS")
    return value


def changelog_channels(allowed_guilds: tuple[str, ...]) -> dict[int, int]:
    channel_id = os.getenv("DISCORD_CHANGELOG_CHANNEL_ID", "")
    if not channel_id.isascii() or not channel_id.isdecimal():
        raise ValueError("Set DISCORD_CHANGELOG_CHANNEL_ID for the D&D server")
    return {int(write_guild_id(allowed_guilds)): int(channel_id)}
