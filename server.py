import os
import time

import httpx
from mcp.server import MCPServer

mcp = MCPServer("D&D Discord")
TOKEN = os.environ["DISCORD_BOT_TOKEN"]
GUILD_ID = os.environ["DISCORD_GUILD_ID"]
BASE = "https://discord.com/api/v10"
FORUM_TYPES = {15, 16}
MESSAGE_TYPES = {0, 5, 10, 11, 12}

def get(path: str, params: dict | None = None):
    for attempt in range(3):
        response = httpx.get(
            BASE + path,
            headers={"Authorization": f"Bot {TOKEN}"},
            params=params,
            timeout=20,
        )
        if response.status_code == 429 and attempt < 2:
            time.sleep(min(float(response.json().get("retry_after", 1)), 10))
            continue
        response.raise_for_status()
        return response.json()


def checked_channel(channel_id: str) -> dict:
    item = get(f"/channels/{channel_id}")
    if item.get("guild_id") != GUILD_ID:
        raise ValueError("Channel is outside the configured server")
    return item


def message_content_enabled() -> bool:
    application = get("/applications/@me")
    flags = int(application.get("flags_new", application.get("flags", 0)))
    return bool(flags & ((1 << 18) | (1 << 19)))


def require_message_content():
    if not message_content_enabled():
        raise RuntimeError(
            "Discord Message Content Intent is disabled for this bot. "
            "Enable it in Developer Portal > Application > Bot > "
            "Privileged Gateway Intents, then retry."
        )


def thread_summary(item: dict) -> dict:
    metadata = item.get("thread_metadata") or {}
    return {
        "id": item["id"],
        "title": item.get("name"),
        "parent_id": item.get("parent_id"),
        "archived": metadata.get("archived", False),
        "locked": metadata.get("locked", False),
        "archive_timestamp": metadata.get("archive_timestamp"),
        "url": f"https://discord.com/channels/{GUILD_ID}/{item['id']}",
    }

def brief(message: dict) -> dict:
    return {
        "id": message["id"],
        "channel_id": message["channel_id"],
        "author": message["author"]["username"],
        "timestamp": message["timestamp"],
        "content": message.get("content", ""),
        "embeds": message.get("embeds", []),
        "attachments": [{"filename": a["filename"], "url": a["url"]} for a in message.get("attachments", [])],
        "url": (f"https://discord.com/channels/{GUILD_ID}/" f"{message['channel_id']}/{message['id']}"),
    }

@mcp.tool()
def list_channels() -> list[dict]:
    channels = get(f"/guilds/{GUILD_ID}/channels")
    return [{"id": c["id"], "name": c.get("name"), "type": c["type"], "topic": c.get("topic"), } for c in channels]


@mcp.tool()
def discord_status() -> dict:
    """Check whether Discord permits this bot to read message text."""
    return {
        "message_content_enabled": message_content_enabled(),
        "guidance": "Enable Message Content Intent on the Discord application's Bot page if false.",
    }

@mcp.tool()
def list_forum_threads(channel_id: str, limit: int = 100, before: str | None = None) -> dict:
    """List active and archived forum posts. Pass next_before to page older posts."""
    item = checked_channel(channel_id)
    if item["type"] not in FORUM_TYPES:
        raise ValueError("This channel is not a forum or media channel")
    active = []
    if not before:
        active = get(f"/guilds/{GUILD_ID}/threads/active")["threads"]
        active = [t for t in active if t.get("parent_id") == channel_id]
    params = {"limit": max(1, min(limit, 100))}
    if before:
        params["before"] = before
    archived = get(f"/channels/{channel_id}/threads/archived/public", params)
    older = archived["threads"]
    return {
        "threads": [thread_summary(t) for t in active + older],
        "has_more_archived": archived.get("has_more", False),
        "next_before": (
            older[-1].get("thread_metadata", {}).get("archive_timestamp")
            if archived.get("has_more") and older else None
        ),
    }


@mcp.tool()
def search_messages(
    query: str,
    limit: int = 10,
    channel_id: str | None = None,
    max_messages: int = 500,
    max_threads: int = 50,
) -> dict:
    """Search accessible history locally. Narrow channel_id for deeper searches."""
    needle = query.strip().casefold()
    if not needle:
        raise ValueError("query must not be empty")
    require_message_content()
    limit = max(1, min(limit, 100))
    max_messages = max(1, min(max_messages, 5000))
    max_threads = max(1, min(max_threads, 500))
    channels = get(f"/guilds/{GUILD_ID}/channels")
    if channel_id:
        channels = [c for c in channels if c["id"] == channel_id]
        if not channels:
            raise ValueError("Channel is not visible in the configured server")
    else:
        channels.sort(key=lambda c: c["type"] not in FORUM_TYPES)

    messages = []
    matching_threads = []
    errors = []
    scanned_messages = 0
    scanned_threads = 0
    incomplete = False

    def scan_history(target_id: str):
        nonlocal scanned_messages, incomplete
        before = None
        while scanned_messages < max_messages and len(messages) < limit:
            params = {"limit": min(100, max_messages - scanned_messages)}
            if before:
                params["before"] = before
            try:
                page = get(f"/channels/{target_id}/messages", params)
            except httpx.HTTPStatusError as exc:
                errors.append({"channel_id": target_id, "status": exc.response.status_code})
                incomplete = True
                return
            if not page:
                return
            scanned_messages += len(page)
            for message in page:
                fields = [message.get("content", "")]
                fields += [
                    str(e.get("title", "")) + " " + str(e.get("description", ""))
                    for e in message.get("embeds", [])
                ]
                fields += [a.get("filename", "") for a in message.get("attachments", [])]
                if needle in " ".join(fields).casefold() and len(messages) < limit:
                    messages.append(brief(message))
            if len(page) < params["limit"]:
                return
            before = page[-1]["id"]
        incomplete = True

    for item in channels:
        if scanned_messages >= max_messages or scanned_threads >= max_threads or len(messages) >= limit:
            incomplete = True
            break
        if item["type"] in MESSAGE_TYPES:
            scan_history(item["id"])
        if item["type"] not in FORUM_TYPES:
            continue
        cursor = None
        while scanned_threads < max_threads and scanned_messages < max_messages and len(messages) < limit:
            try:
                listing = list_forum_threads(item["id"], before=cursor)
            except httpx.HTTPStatusError as exc:
                errors.append({"channel_id": item["id"], "status": exc.response.status_code})
                incomplete = True
                break
            for thread in listing["threads"]:
                if scanned_threads >= max_threads or scanned_messages >= max_messages or len(messages) >= limit:
                    incomplete = True
                    break
                scanned_threads += 1
                if needle in (thread["title"] or "").casefold():
                    matching_threads.append(thread)
                scan_history(thread["id"])
            cursor = listing["next_before"]
            if not listing["has_more_archived"] or not cursor:
                break
        if scanned_threads >= max_threads:
            incomplete = True

    return {
        "messages": messages,
        "matching_threads": matching_threads,
        "scanned_messages": scanned_messages,
        "scanned_threads": scanned_threads,
        "incomplete": incomplete,
        "errors": errors,
        "note": "Case-insensitive substring search, newest history first. "
                "Narrow channel_id or raise scan caps when incomplete.",
    }

@mcp.tool()
def channel_history(channel_id: str, limit: int = 50, before: str | None = None) -> list[dict]:
    """Read a text channel or forum thread; page older messages with before."""
    require_message_content()
    item = checked_channel(channel_id)
    if item["type"] in FORUM_TYPES:
        raise ValueError("Forum posts are threads. Use list_forum_threads first.")
    if item["type"] not in MESSAGE_TYPES:
        raise ValueError("This channel type has no readable message history")
    params = {"limit": max(1, min(limit, 100))}
    if before:
        params["before"] = before
    return [brief(message) for message in get(f"/channels/{channel_id}/messages", params)]

if __name__ == "__main__":
    mcp.run()
