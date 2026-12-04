"""Run continuously to mirror guild message activity into a private changelog."""

import logging
import os
from pathlib import Path

import discord
from dotenv import load_dotenv
from discord_config import changelog_channels, guild_ids


load_dotenv(Path(__file__).with_name(".env"))
GUILD_IDS = guild_ids()
CHANGELOG_CHANNELS = changelog_channels(GUILD_IDS)
TOKEN = os.environ["DISCORD_BOT_TOKEN"]

intents = discord.Intents.none()
intents.guilds = True
intents.guild_messages = True
intents.guild_reactions = True
intents.message_content = True


def link(guild_id: int, channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"


def excerpt(value: str | None) -> str:
    if not value:
        return "[no text]"
    value = value.replace("```", "'''")
    return value[:500] + ("…" if len(value) > 500 else "")


class ChangelogBot(discord.Client):
    async def setup_hook(self) -> None:
        self.changelogs = {}
        for guild_id, channel_id in CHANGELOG_CHANNELS.items():
            channel = await self.fetch_channel(channel_id)
            if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild_id:
                raise RuntimeError(f"Invalid changelog channel for server {guild_id}")
            self.changelogs[guild_id] = channel

    def tracked(self, guild_id: int | None, channel_id: int) -> bool:
        return guild_id in CHANGELOG_CHANNELS and channel_id != CHANGELOG_CHANNELS[guild_id]

    async def log_change(self, guild_id: int, text: str) -> None:
        try:
            await self.changelogs[guild_id].send(
                text[:2000],
                allowed_mentions=discord.AllowedMentions.none(),
                suppress_embeds=True,
            )
        except discord.HTTPException:
            logging.exception("Could not post changelog entry")

    async def on_ready(self) -> None:
        logging.info("Changelog listener connected as %s", self.user)

    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        if self.tracked(channel.guild.id, channel.id):
            await self.log_change(
                channel.guild.id,
                f"**Channel created**: {channel.name} (`{channel.id}`), type {channel.type}"
                f"\nCategory: {channel.category.name if channel.category else '[none]'}",
            )

    async def on_guild_channel_update(self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel) -> None:
        if not self.tracked(after.guild.id, after.id):
            return
        changes = []
        for field in ("name", "position", "category_id", "topic", "nsfw", "overwrites"):
            if getattr(before, field, None) != getattr(after, field, None):
                changes.append(f"{field}: {excerpt(str(getattr(before, field, None)))} → {excerpt(str(getattr(after, field, None)))}")
        if changes:
            await self.log_change(after.guild.id, f"**Channel updated**: {after.name} (`{after.id}`)\n" + "\n".join(changes))

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if self.tracked(channel.guild.id, channel.id):
            await self.log_change(channel.guild.id, f"**Channel deleted**: {channel.name} (`{channel.id}`), type {channel.type}")

    async def on_thread_create(self, thread: discord.Thread) -> None:
        if self.tracked(thread.guild.id, thread.id):
            await self.log_change(thread.guild.id, f"**Thread created**: {thread.name}\n{link(thread.guild.id, thread.id, thread.id)}")

    async def on_thread_update(self, before: discord.Thread, after: discord.Thread) -> None:
        if not self.tracked(after.guild.id, after.id):
            return
        changes = []
        for field in ("name", "archived", "locked", "applied_tags"):
            if getattr(before, field, None) != getattr(after, field, None):
                changes.append(f"{field}: {excerpt(str(getattr(before, field, None)))} → {excerpt(str(getattr(after, field, None)))}")
        if changes:
            await self.log_change(after.guild.id, f"**Thread updated**: {after.name}\n{link(after.guild.id, after.id, after.id)}\n" + "\n".join(changes))

    async def on_thread_delete(self, thread: discord.Thread) -> None:
        if self.tracked(thread.guild.id, thread.id):
            await self.log_change(thread.guild.id, f"**Thread deleted**: {thread.name} (`{thread.id}`)")

    async def on_message(self, message: discord.Message) -> None:
        if not self.tracked(message.guild.id if message.guild else None, message.channel.id):
            return
        files = ", ".join(a.filename for a in message.attachments)
        extra = f"\nAttachments: {excerpt(files)}" if files else ""
        await self.log_change(message.guild.id,
            f"**Message created** by {message.author} (`{message.author.id}`) "
            f"in <#{message.channel.id}>\n{message.jump_url}\n{excerpt(message.content)}{extra}"
        )

    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        if not self.tracked(payload.guild_id, payload.channel_id):
            return
        data = payload.data
        changes = []
        if "content" in data:
            previous = payload.cached_message.content if payload.cached_message else None
            if previous != data["content"]:
                changes.append(f"Text: {excerpt(previous) if previous is not None else '[previous text unavailable]'} → {excerpt(data['content'])}")
        if "pinned" in data:
            previous_pin = payload.cached_message.pinned if payload.cached_message else None
            if previous_pin != data["pinned"]:
                changes.append("Pinned" if data["pinned"] else "Unpinned")
        if "attachments" in data:
            changes.append("Attachments updated")
        if not changes:
            return  # Discord also sends embed-only refreshes.
        await self.log_change(payload.guild_id,
            f"**Message updated** in <#{payload.channel_id}>\n"
            f"{link(payload.guild_id, payload.channel_id, payload.message_id)}\n" + "\n".join(changes)
        )

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if not self.tracked(payload.guild_id, payload.channel_id):
            return
        previous = payload.cached_message
        detail = f"\nPrevious text: {excerpt(previous.content)}" if previous else "\nPrevious text unavailable"
        await self.log_change(payload.guild_id,
            f"**Message deleted** in <#{payload.channel_id}>\n"
            f"{link(payload.guild_id, payload.channel_id, payload.message_id)}{detail}"
        )

    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent) -> None:
        if not self.tracked(payload.guild_id, payload.channel_id):
            return
        ids = ", ".join(f"`{message_id}`" for message_id in sorted(payload.message_ids))
        await self.log_change(payload.guild_id,
            f"**{len(payload.message_ids)} messages bulk deleted** in <#{payload.channel_id}>\n{ids}"
        )

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        if self.tracked(payload.guild_id, payload.channel_id):
            await self.log_change(payload.guild_id,
                f"**Reaction added** {payload.emoji} by <@{payload.user_id}>\n"
                f"{link(payload.guild_id, payload.channel_id, payload.message_id)}"
            )

    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        if self.tracked(payload.guild_id, payload.channel_id):
            await self.log_change(payload.guild_id,
                f"**Reaction removed** {payload.emoji} by <@{payload.user_id}>\n"
                f"{link(payload.guild_id, payload.channel_id, payload.message_id)}"
            )

    async def on_raw_reaction_clear(self, payload: discord.RawReactionClearEvent) -> None:
        if self.tracked(payload.guild_id, payload.channel_id):
            await self.log_change(payload.guild_id, f"**All reactions cleared**\n{link(payload.guild_id, payload.channel_id, payload.message_id)}")

    async def on_raw_reaction_clear_emoji(self, payload: discord.RawReactionClearEmojiEvent) -> None:
        if self.tracked(payload.guild_id, payload.channel_id):
            await self.log_change(payload.guild_id,
                f"**Reaction cleared** {payload.emoji}\n{link(payload.guild_id, payload.channel_id, payload.message_id)}"
            )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ChangelogBot(intents=intents, max_messages=10000).run(TOKEN, log_handler=None)
