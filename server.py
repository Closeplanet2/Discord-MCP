import os
import time
from urllib.parse import quote

import httpx
from mcp.server import MCPServer
from discord_config import guild_ids, write_guild_id

mcp = MCPServer("D&D Discord")
TOKEN = os.environ["DISCORD_BOT_TOKEN"]
GUILD_IDS = guild_ids()
GUILD_ID = GUILD_IDS[0]  # Legacy default for one-server installations.
WRITE_GUILD_ID = write_guild_id(GUILD_IDS)
BASE = "https://discord.com/api/v10"
FORUM_TYPES = {15, 16}
MESSAGE_TYPES = {0, 5, 10, 11, 12}
CHANNEL_TYPES = {
    "text": 0, "voice": 2, "category": 4, "announcement": 5,
    "stage": 13, "forum": 15, "media": 16,
}

def request(method: str, path: str, params: dict | None = None, data: dict | list | None = None):
    for attempt in range(3):
        response = httpx.request(
            method,
            BASE + path,
            headers={"Authorization": f"Bot {TOKEN}"},
            params=params,
            json=data,
            timeout=20,
        )
        if response.status_code == 429 and attempt < 2:
            time.sleep(min(float(response.json().get("retry_after", 1)), 10))
            continue
        response.raise_for_status()
        return None if response.status_code == 204 else response.json()


def get(path: str, params: dict | None = None):
    return request("GET", path, params=params)


def snowflake(value: str, name: str) -> str:
    if not value or not value.isascii() or not value.isdecimal():
        raise ValueError(f"{name} must be a Discord numeric ID")
    return value


def checked_channel(channel_id: str) -> dict:
    channel_id = snowflake(channel_id, "channel_id")
    item = get(f"/channels/{channel_id}")
    if item.get("guild_id") not in GUILD_IDS:
        raise ValueError("Channel is outside the configured servers")
    return item


def managed_channel(channel_id: str) -> dict:
    item = checked_channel(channel_id)
    if item["guild_id"] != WRITE_GUILD_ID:
        raise ValueError("Channels can only be changed in the configured D&D server")
    return item


def checked_category_id(value: str) -> str:
    item = managed_channel(value)
    if item["type"] != CHANNEL_TYPES["category"]:
        raise ValueError("category_id must identify a D&D server category")
    return item["id"]


def channel_name(value: str) -> str:
    if not 1 <= len(value) <= 100 or not value.strip():
        raise ValueError("Channel name must be 1–100 nonblank characters")
    return value


def selected_guild(guild_id: str | None) -> str:
    if guild_id is None:
        if len(GUILD_IDS) != 1:
            raise ValueError("Pass guild_id when multiple servers are configured")
        return GUILD_ID
    guild_id = snowflake(guild_id, "guild_id")
    if guild_id not in GUILD_IDS:
        raise ValueError("Server is outside the configured servers")
    return guild_id


def message_channel(channel_id: str) -> dict:
    item = checked_channel(channel_id)
    if item["type"] not in MESSAGE_TYPES:
        raise ValueError("Use a text, announcement, or thread channel ID for messages")
    return item


def writable_channel(channel_id: str) -> dict:
    item = message_channel(channel_id)
    if item["guild_id"] != WRITE_GUILD_ID:
        raise ValueError("Messages can only be changed in the configured D&D server")
    return item


def message_path(channel_id: str, message_id: str) -> str:
    message_channel(channel_id)
    message_id = snowflake(message_id, "message_id")
    return f"/channels/{channel_id}/messages/{message_id}"


def writable_message_path(channel_id: str, message_id: str) -> str:
    writable_channel(channel_id)
    return f"/channels/{channel_id}/messages/{snowflake(message_id, 'message_id')}"


def emoji_path(emoji: str) -> str:
    if not emoji or len(emoji) > 100:
        raise ValueError("emoji must be a Unicode emoji or custom name:id")
    return quote(emoji, safe="")


def mentions(allow_mentions: bool) -> dict:
    return {
        "parse": ["users", "roles", "everyone"] if allow_mentions else [],
        "replied_user": allow_mentions,
    }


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


def thread_summary(item: dict, guild_id: str) -> dict:
    metadata = item.get("thread_metadata") or {}
    return {
        "id": item["id"],
        "title": item.get("name"),
        "parent_id": item.get("parent_id"),
        "archived": metadata.get("archived", False),
        "locked": metadata.get("locked", False),
        "archive_timestamp": metadata.get("archive_timestamp"),
        "url": f"https://discord.com/channels/{guild_id}/{item['id']}",
    }


def channel_summary(item: dict) -> dict:
    return {
        "id": item["id"],
        "guild_id": item.get("guild_id"),
        "name": item.get("name"),
        "type": item["type"],
        "parent_id": item.get("parent_id"),
        "position": item.get("position"),
        "topic": item.get("topic"),
        "nsfw": item.get("nsfw", False),
        "permission_overwrites": item.get("permission_overwrites", []),
        "available_tags": item.get("available_tags", []),
        "url": f"https://discord.com/channels/{item.get('guild_id')}/{item['id']}",
    }


def permission_overwrites(items: list[dict]) -> list[dict]:
    result = []
    seen = set()
    for item in items:
        target = snowflake(str(item["id"]), "overwrite id")
        kind = item["type"]
        if kind not in (0, 1):
            raise ValueError("Overwrite type must be 0 (role) or 1 (member)")
        allow = snowflake(str(item.get("allow", "0")), "allow")
        deny = snowflake(str(item.get("deny", "0")), "deny")
        if int(allow) & int(deny):
            raise ValueError("The same permission cannot be both allowed and denied")
        if (kind, target) in seen:
            raise ValueError("Duplicate permission overwrite target")
        seen.add((kind, target))
        result.append({"id": target, "type": kind, "allow": allow, "deny": deny})
    return result


def forum_tags(items: list[dict]) -> list[dict]:
    result = []
    for item in items:
        name = item.get("name", "")
        if not 1 <= len(name) <= 20 or not name.strip():
            raise ValueError("Forum tag name must be 1–20 nonblank characters")
        tag = {"name": name, "moderated": bool(item.get("moderated", False))}
        if item.get("id") is not None:
            tag["id"] = snowflake(str(item["id"]), "tag id")
        if item.get("emoji_id") is not None:
            tag["emoji_id"] = snowflake(str(item["emoji_id"]), "emoji_id")
        if item.get("emoji_name") is not None:
            tag["emoji_name"] = item["emoji_name"]
        if tag.get("emoji_id") and tag.get("emoji_name"):
            raise ValueError("A forum tag can have only one emoji")
        result.append(tag)
    if len(result) > 20:
        raise ValueError("A forum channel supports at most 20 tags")
    return result

def brief(message: dict, guild_id: str) -> dict:
    return {
        "id": message["id"],
        "channel_id": message["channel_id"],
        "author": message["author"]["username"],
        "author_id": message["author"]["id"],
        "timestamp": message["timestamp"],
        "edited_timestamp": message.get("edited_timestamp"),
        "content": message.get("content", ""),
        "embeds": message.get("embeds", []),
        "reactions": message.get("reactions", []),
        "pinned": message.get("pinned", False),
        "message_reference": message.get("message_reference"),
        "attachments": [{"filename": a["filename"], "url": a["url"]} for a in message.get("attachments", [])],
        "url": (f"https://discord.com/channels/{guild_id}/" f"{message['channel_id']}/{message['id']}"),
    }

@mcp.tool()
def list_guilds() -> list[dict]:
    """List the configured servers that this bot can access."""
    return [{"id": guild_id, "name": get(f"/guilds/{guild_id}")["name"]} for guild_id in GUILD_IDS]


@mcp.tool()
def list_channels(guild_id: str | None = None) -> list[dict]:
    """List channels in one configured server. Pass guild_id when using multiple servers."""
    guild_id = selected_guild(guild_id)
    channels = get(f"/guilds/{guild_id}/channels")
    return [channel_summary(c) for c in channels]


@mcp.tool()
def get_channel(channel_id: str) -> dict:
    """Read a channel or category, including its parent, settings, and permission overwrites."""
    return channel_summary(checked_channel(channel_id))


@mcp.tool()
def discord_status() -> dict:
    """Check whether Discord permits this bot to read message text."""
    return {
        "message_content_enabled": message_content_enabled(),
        "guidance": "Enable Message Content Intent on the Discord application's Bot page if false.",
    }


@mcp.tool()
def message_permissions(channel_id: str) -> dict:
    """Show the bot's effective message and management permissions in a channel, category, or thread."""
    item = checked_channel(channel_id)
    bot_id = get("/users/@me")["id"]
    permissions = int(get(f"/channels/{channel_id}/permissions/member/{bot_id}")["permissions"])
    flags = {
        "manage_channels": 4,
        "view_channel": 10,
        "send_messages": 11,
        "manage_messages": 13,
        "embed_links": 14,
        "attach_files": 15,
        "read_message_history": 16,
        "add_reactions": 6,
        "send_messages_in_threads": 38,
        "manage_roles": 28,
        "manage_threads": 34,
        "create_public_threads": 35,
        "create_private_threads": 36,
        "pin_messages": 51,
    }
    return {
        "channel_id": channel_id,
        "is_thread": item["type"] in {10, 11, 12},
        "permissions": {name: bool(permissions & (1 << bit)) for name, bit in flags.items()},
    }

@mcp.tool()
def list_forum_threads(channel_id: str, limit: int = 100, before: str | None = None) -> dict:
    """List active and archived forum posts. Pass next_before to page older posts."""
    item = checked_channel(channel_id)
    guild_id = item["guild_id"]
    if item["type"] not in FORUM_TYPES:
        raise ValueError("This channel is not a forum or media channel")
    active = []
    if not before:
        active = get(f"/guilds/{guild_id}/threads/active")["threads"]
        active = [t for t in active if t.get("parent_id") == channel_id]
    params = {"limit": max(1, min(limit, 100))}
    if before:
        params["before"] = before
    archived = get(f"/channels/{channel_id}/threads/archived/public", params)
    older = archived["threads"]
    return {
        "threads": [thread_summary(t, guild_id) for t in active + older],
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
    guild_id: str | None = None,
) -> dict:
    """Search accessible history locally. Narrow channel_id for deeper searches."""
    needle = query.strip().casefold()
    if not needle:
        raise ValueError("query must not be empty")
    require_message_content()
    limit = max(1, min(limit, 100))
    max_messages = max(1, min(max_messages, 5000))
    max_threads = max(1, min(max_threads, 500))
    if channel_id:
        channel_guild = checked_channel(channel_id)["guild_id"]
        if guild_id is not None and selected_guild(guild_id) != channel_guild:
            raise ValueError("Channel does not belong to the selected server")
        guild_id = channel_guild
    else:
        guild_id = selected_guild(guild_id)
    channels = get(f"/guilds/{guild_id}/channels")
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
                    messages.append(brief(message, guild_id))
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
    return [brief(message, item["guild_id"]) for message in get(f"/channels/{channel_id}/messages", params)]


@mcp.tool()
def get_message(channel_id: str, message_id: str) -> dict:
    """Read one message by its channel and message ID."""
    require_message_content()
    path = message_path(channel_id, message_id)
    return brief(get(path), checked_channel(channel_id)["guild_id"])


@mcp.tool()
def send_message(
    channel_id: str,
    content: str = "",
    reply_to: str | None = None,
    embeds: list[dict] | None = None,
    allow_mentions: bool = False,
) -> dict:
    """Post a message or reply in a text channel or thread. Mentions are off by default."""
    guild_id = writable_channel(channel_id)["guild_id"]
    if len(content) > 2000:
        raise ValueError("content exceeds Discord's 2000-character limit")
    if embeds is not None and len(embeds) > 10:
        raise ValueError("Discord allows at most 10 embeds")
    if not content and not embeds:
        raise ValueError("Provide content or embeds")
    body = {"content": content, "allowed_mentions": mentions(allow_mentions)}
    if embeds is not None:
        body["embeds"] = embeds
    if reply_to:
        body["message_reference"] = {
            "message_id": snowflake(reply_to, "reply_to"),
            "channel_id": channel_id,
            "guild_id": guild_id,
            "fail_if_not_exists": True,
        }
    return brief(request("POST", f"/channels/{channel_id}/messages", data=body), guild_id)


@mcp.tool()
def edit_message(
    channel_id: str,
    message_id: str,
    content: str | None = None,
    embeds: list[dict] | None = None,
    allow_mentions: bool = False,
) -> dict:
    """Edit a message authored by the bot. Discord does not allow editing others' text."""
    path = writable_message_path(channel_id, message_id)
    if content is None and embeds is None:
        raise ValueError("Provide content or embeds to edit")
    if content is not None and len(content) > 2000:
        raise ValueError("content exceeds Discord's 2000-character limit")
    if embeds is not None and len(embeds) > 10:
        raise ValueError("Discord allows at most 10 embeds")
    body = {"allowed_mentions": mentions(allow_mentions)}
    if content is not None:
        body["content"] = content
    if embeds is not None:
        body["embeds"] = embeds
    return brief(request("PATCH", path, data=body), checked_channel(channel_id)["guild_id"])


@mcp.tool()
def delete_message(channel_id: str, message_id: str) -> dict:
    """Delete a message. Other authors' messages require Manage Messages."""
    path = writable_message_path(channel_id, message_id)
    request("DELETE", path)
    return {"deleted": True, "channel_id": channel_id, "message_id": message_id}


@mcp.tool()
def bulk_delete_messages(channel_id: str, message_ids: list[str]) -> dict:
    """Delete 2–100 recent messages; requires Manage Messages, max age 14 days."""
    writable_channel(channel_id)
    ids = [snowflake(value, "message_id") for value in message_ids]
    if not 2 <= len(ids) <= 100 or len(set(ids)) != len(ids):
        raise ValueError("Provide 2–100 distinct message IDs")
    request("POST", f"/channels/{channel_id}/messages/bulk-delete", data={"messages": ids})
    return {"deleted": len(ids), "channel_id": channel_id}


@mcp.tool()
def crosspost_message(channel_id: str, message_id: str) -> dict:
    """Publish an announcement message to channels following it."""
    item = writable_channel(channel_id)
    if item["type"] != 5:
        raise ValueError("Crossposting requires an announcement channel")
    path = writable_message_path(channel_id, message_id)
    return brief(request("POST", path + "/crosspost"), item["guild_id"])


@mcp.tool()
def add_reaction(channel_id: str, message_id: str, emoji: str) -> dict:
    """React as the bot with Unicode emoji or a custom emoji name:id."""
    path = writable_message_path(channel_id, message_id)
    request("PUT", path + f"/reactions/{emoji_path(emoji)}/@me")
    return {"reacted": True, "message_id": message_id, "emoji": emoji}


@mcp.tool()
def remove_reaction(
    channel_id: str, message_id: str, emoji: str, user_id: str | None = None
) -> dict:
    """Remove the bot's reaction, or another user's with Manage Messages."""
    path = writable_message_path(channel_id, message_id)
    user = snowflake(user_id, "user_id") if user_id else "@me"
    request("DELETE", path + f"/reactions/{emoji_path(emoji)}/{user}")
    return {"removed": True, "message_id": message_id, "emoji": emoji, "user_id": user}


@mcp.tool()
def list_reactions(
    channel_id: str, message_id: str, emoji: str,
    limit: int = 25, after: str | None = None,
) -> list[dict]:
    """List users who reacted with an emoji; page with after user ID."""
    path = message_path(channel_id, message_id)
    params = {"limit": max(1, min(limit, 100))}
    if after:
        params["after"] = snowflake(after, "after")
    users = get(path + f"/reactions/{emoji_path(emoji)}", params)
    return [{"id": user["id"], "username": user["username"]} for user in users]


@mcp.tool()
def clear_reactions(channel_id: str, message_id: str, emoji: str | None = None) -> dict:
    """Remove all reactions, or all of one emoji; requires Manage Messages."""
    path = writable_message_path(channel_id, message_id) + "/reactions"
    if emoji:
        path += f"/{emoji_path(emoji)}"
    request("DELETE", path)
    return {"cleared": True, "message_id": message_id, "emoji": emoji}


@mcp.tool()
def list_pins(channel_id: str, limit: int = 50, before: str | None = None) -> dict:
    """Read pinned messages; pass next_before to page older pins."""
    require_message_content()
    guild_id = message_channel(channel_id)["guild_id"]
    params = {"limit": max(1, min(limit, 50))}
    if before:
        params["before"] = before
    result = get(f"/channels/{channel_id}/messages/pins", params)
    items = result["items"]
    return {
        "items": [{"pinned_at": item["pinned_at"], "message": brief(item["message"], guild_id)} for item in items],
        "has_more": result.get("has_more", False),
        "next_before": items[-1]["pinned_at"] if result.get("has_more") and items else None,
    }


@mcp.tool()
def pin_message(channel_id: str, message_id: str) -> dict:
    """Pin a message; requires Pin Messages permission."""
    writable_message_path(channel_id, message_id)
    request("PUT", f"/channels/{channel_id}/messages/pins/{message_id}")
    return {"pinned": True, "message_id": message_id}


@mcp.tool()
def unpin_message(channel_id: str, message_id: str) -> dict:
    """Unpin a message; requires Pin Messages permission."""
    writable_message_path(channel_id, message_id)
    request("DELETE", f"/channels/{channel_id}/messages/pins/{message_id}")
    return {"unpinned": True, "message_id": message_id}


@mcp.tool()
def create_channel(
    name: str,
    kind: str = "text",
    category_id: str | None = None,
    topic: str | None = None,
    nsfw: bool | None = None,
    position: int | None = None,
    rate_limit_per_user: int | None = None,
    bitrate: int | None = None,
    user_limit: int | None = None,
    overwrites: list[dict] | None = None,
    available_tags: list[dict] | None = None,
) -> dict:
    """Create a D&D channel or category. Kinds: text, voice, category, announcement, stage, forum, media."""
    if kind not in CHANNEL_TYPES:
        raise ValueError(f"kind must be one of: {', '.join(CHANNEL_TYPES)}")
    body = {"name": channel_name(name), "type": CHANNEL_TYPES[kind]}
    if category_id is not None:
        if kind == "category":
            raise ValueError("A category cannot have a parent category")
        body["parent_id"] = checked_category_id(category_id)
    if topic is not None:
        if kind not in {"text", "announcement", "forum", "media"}:
            raise ValueError("This channel type does not support a topic")
        if len(topic) > (4096 if kind in {"forum", "media"} else 1024):
            raise ValueError("Topic exceeds Discord's length limit")
        body["topic"] = topic
    if nsfw is not None:
        if kind == "category":
            raise ValueError("A category cannot be age-restricted")
        body["nsfw"] = nsfw
    if position is not None:
        if position < 0:
            raise ValueError("position must be nonnegative")
        body["position"] = position
    if rate_limit_per_user is not None:
        if kind not in {"text", "voice", "stage", "forum", "media"} or not 0 <= rate_limit_per_user <= 21600:
            raise ValueError("Invalid slowmode for this channel type")
        body["rate_limit_per_user"] = rate_limit_per_user
    if bitrate is not None or user_limit is not None:
        if kind not in {"voice", "stage"}:
            raise ValueError("bitrate and user_limit require a voice or stage channel")
        if bitrate is not None:
            if bitrate < 8000:
                raise ValueError("bitrate must be at least 8000")
            body["bitrate"] = bitrate
        if user_limit is not None:
            if not 0 <= user_limit <= (10000 if kind == "stage" else 99):
                raise ValueError("Invalid voice user limit")
            body["user_limit"] = user_limit
    if overwrites is not None:
        body["permission_overwrites"] = permission_overwrites(overwrites)
    if available_tags is not None:
        if kind not in {"forum", "media"}:
            raise ValueError("Tags require a forum or media channel")
        body["available_tags"] = forum_tags(available_tags)
    return channel_summary(request("POST", f"/guilds/{WRITE_GUILD_ID}/channels", data=body))


@mcp.tool()
def edit_channel(
    channel_id: str,
    name: str | None = None,
    topic: str | None = None,
    clear_topic: bool = False,
    nsfw: bool | None = None,
    rate_limit_per_user: int | None = None,
    bitrate: int | None = None,
    user_limit: int | None = None,
    overwrites: list[dict] | None = None,
    available_tags: list[dict] | None = None,
) -> dict:
    """Edit a D&D channel or category. Pass overwrites/tags as the complete replacement list."""
    item = managed_channel(channel_id)
    kind = item["type"]
    if kind in {10, 11, 12}:
        raise ValueError("Use edit_thread for thread settings")
    body = {}
    if name is not None:
        body["name"] = channel_name(name)
    if topic is not None or clear_topic:
        if kind not in {0, 5, 15, 16} or (topic is not None and clear_topic):
            raise ValueError("Invalid topic change for this channel")
        if topic is not None and len(topic) > (4096 if kind in {15, 16} else 1024):
            raise ValueError("Topic exceeds Discord's length limit")
        body["topic"] = None if clear_topic else topic
    if nsfw is not None:
        if kind == 4:
            raise ValueError("A category cannot be age-restricted")
        body["nsfw"] = nsfw
    if rate_limit_per_user is not None:
        if kind not in {0, 2, 13, 15, 16} or not 0 <= rate_limit_per_user <= 21600:
            raise ValueError("Invalid slowmode for this channel")
        body["rate_limit_per_user"] = rate_limit_per_user
    if bitrate is not None or user_limit is not None:
        if kind not in {2, 13}:
            raise ValueError("bitrate and user_limit require a voice or stage channel")
        if bitrate is not None:
            if bitrate < 8000:
                raise ValueError("bitrate must be at least 8000")
            body["bitrate"] = bitrate
        if user_limit is not None:
            if not 0 <= user_limit <= (10000 if kind == 13 else 99):
                raise ValueError("Invalid voice user limit")
            body["user_limit"] = user_limit
    if overwrites is not None:
        body["permission_overwrites"] = permission_overwrites(overwrites)
    if available_tags is not None:
        if kind not in {15, 16}:
            raise ValueError("Tags require a forum or media channel")
        body["available_tags"] = forum_tags(available_tags)
    if not body:
        raise ValueError("Provide at least one setting to change")
    return channel_summary(request("PATCH", f"/channels/{channel_id}", data=body))


@mcp.tool()
def move_channel(
    channel_id: str,
    position: int | None = None,
    category_id: str | None = None,
    move_to_root: bool = False,
    sync_permissions: bool = False,
) -> dict:
    """Reorder a D&D channel, move it into a category, or move it to the top level."""
    item = managed_channel(channel_id)
    if item["type"] in {10, 11, 12}:
        raise ValueError("Threads cannot be moved between categories")
    if category_id is not None and move_to_root:
        raise ValueError("Choose category_id or move_to_root, not both")
    if position is None and category_id is None and not move_to_root:
        raise ValueError("Provide a position or category move")
    body = {"id": item["id"]}
    if position is not None:
        if position < 0:
            raise ValueError("position must be nonnegative")
        body["position"] = position
    if category_id is not None or move_to_root:
        if item["type"] == 4:
            raise ValueError("A category cannot be moved inside another category")
        body["parent_id"] = checked_category_id(category_id) if category_id else None
        if sync_permissions:
            body["lock_permissions"] = True
    elif sync_permissions:
        raise ValueError("sync_permissions requires a category move")
    request("PATCH", f"/guilds/{WRITE_GUILD_ID}/channels", data=[body])
    return channel_summary(get(f"/channels/{channel_id}"))


@mcp.tool()
def delete_channel(channel_id: str, allow_changelog_delete: bool = False) -> dict:
    """Permanently delete a D&D channel, category, or thread. Category children remain uncategorized."""
    item = managed_channel(channel_id)
    if channel_id == os.getenv("DISCORD_CHANGELOG_CHANNEL_ID") and not allow_changelog_delete:
        raise ValueError("Deleting the changelog channel requires allow_changelog_delete=true")
    deleted = request("DELETE", f"/channels/{channel_id}")
    return channel_summary(deleted or item)


@mcp.tool()
def set_channel_permissions(channel_id: str, target_id: str, target_type: str, allow: str = "0", deny: str = "0") -> dict:
    """Set one role/member permission overwrite on a D&D channel or category. Values are decimal permission bitfields."""
    managed_channel(channel_id)
    if target_type not in {"role", "member"}:
        raise ValueError("target_type must be role or member")
    target_id = snowflake(target_id, "target_id")
    overwrite = permission_overwrites([{
        "id": target_id, "type": 0 if target_type == "role" else 1,
        "allow": allow, "deny": deny,
    }])[0]
    request("PUT", f"/channels/{channel_id}/permissions/{target_id}", data={
        "type": overwrite["type"], "allow": overwrite["allow"], "deny": overwrite["deny"],
    })
    return {"channel_id": channel_id, **overwrite}


@mcp.tool()
def delete_channel_permissions(channel_id: str, target_id: str) -> dict:
    """Remove one role/member permission overwrite from a D&D channel or category."""
    managed_channel(channel_id)
    target_id = snowflake(target_id, "target_id")
    request("DELETE", f"/channels/{channel_id}/permissions/{target_id}")
    return {"channel_id": channel_id, "target_id": target_id, "removed": True}


@mcp.tool()
def create_forum_post(
    forum_channel_id: str,
    title: str,
    content: str = "",
    embeds: list[dict] | None = None,
    tag_ids: list[str] | None = None,
    auto_archive_duration: int | None = None,
    allow_mentions: bool = False,
) -> dict:
    """Create a D&D forum/media post with its opening message."""
    item = managed_channel(forum_channel_id)
    if item["type"] not in FORUM_TYPES:
        raise ValueError("Use a forum or media channel ID")
    if not content and not embeds:
        raise ValueError("Provide content or embeds for the opening message")
    if len(content) > 2000 or (embeds is not None and len(embeds) > 10):
        raise ValueError("Opening message exceeds Discord's content or embed limit")
    message = {"content": content, "allowed_mentions": mentions(allow_mentions)}
    if embeds is not None:
        message["embeds"] = embeds
    body = {"name": channel_name(title), "message": message}
    if tag_ids is not None:
        body["applied_tags"] = [snowflake(value, "tag_id") for value in tag_ids]
    if auto_archive_duration is not None:
        if auto_archive_duration not in {60, 1440, 4320, 10080}:
            raise ValueError("Invalid auto_archive_duration")
        body["auto_archive_duration"] = auto_archive_duration
    created = request("POST", f"/channels/{forum_channel_id}/threads", data=body)
    result = thread_summary(created, WRITE_GUILD_ID)
    if created.get("message"):
        result["opening_message"] = brief(created["message"], WRITE_GUILD_ID)
    return result


@mcp.tool()
def create_thread(
    channel_id: str,
    name: str,
    from_message_id: str | None = None,
    private: bool = False,
    auto_archive_duration: int | None = None,
) -> dict:
    """Create a public/private thread in a D&D text channel, optionally from a message."""
    item = managed_channel(channel_id)
    if item["type"] not in {0, 5}:
        raise ValueError("Use a text or announcement channel; use create_forum_post for forums")
    if private and from_message_id:
        raise ValueError("A thread from a message cannot be private")
    body = {"name": channel_name(name)}
    if auto_archive_duration is not None:
        if auto_archive_duration not in {60, 1440, 4320, 10080}:
            raise ValueError("Invalid auto_archive_duration")
        body["auto_archive_duration"] = auto_archive_duration
    if from_message_id:
        path = f"/channels/{channel_id}/messages/{snowflake(from_message_id, 'from_message_id')}/threads"
    else:
        path = f"/channels/{channel_id}/threads"
        body["type"] = 12 if private else 11
    return thread_summary(request("POST", path, data=body), WRITE_GUILD_ID)


@mcp.tool()
def edit_thread(
    thread_id: str,
    name: str | None = None,
    archived: bool | None = None,
    locked: bool | None = None,
    tag_ids: list[str] | None = None,
) -> dict:
    """Rename, archive, lock, or retag a D&D thread or forum post."""
    item = managed_channel(thread_id)
    if item["type"] not in {10, 11, 12}:
        raise ValueError("thread_id must identify a thread")
    body = {}
    if name is not None:
        body["name"] = channel_name(name)
    if archived is not None:
        body["archived"] = archived
    if locked is not None:
        body["locked"] = locked
    if tag_ids is not None:
        parent = managed_channel(item["parent_id"])
        if parent["type"] not in FORUM_TYPES:
            raise ValueError("Tags require a forum or media post")
        body["applied_tags"] = [snowflake(value, "tag_id") for value in tag_ids]
    if not body:
        raise ValueError("Provide at least one thread setting to change")
    return thread_summary(request("PATCH", f"/channels/{thread_id}", data=body), WRITE_GUILD_ID)


if __name__ == "__main__":
    mcp.run()
