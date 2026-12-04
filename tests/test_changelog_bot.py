import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault("DISCORD_BOT_TOKEN", "test-token")
os.environ.setdefault("DISCORD_GUILD_ID", "123")
os.environ.setdefault("DISCORD_GUILD_IDS", "123")
os.environ.setdefault("DISCORD_WRITE_GUILD_ID", os.environ["DISCORD_GUILD_ID"])
os.environ.setdefault("DISCORD_CHANGELOG_CHANNEL_ID", "456")

import changelog_bot


class ChangelogTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = changelog_bot.ChangelogBot(intents=changelog_bot.intents)
        self.bot.log_change = AsyncMock()

    async def asyncTearDown(self):
        await self.bot.close()

    async def test_changelog_does_not_log_itself(self):
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            channel=SimpleNamespace(id=456),
        )
        await self.bot.on_message(message)
        self.bot.log_change.assert_not_awaited()

    async def test_uncached_edit_still_logs_new_text(self):
        payload = SimpleNamespace(
            guild_id=123, channel_id=789, message_id=101,
            data={"content": "New text"}, cached_message=None,
        )
        await self.bot.on_raw_message_edit(payload)
        entry = self.bot.log_change.await_args.args[1]
        self.assertIn("New text", entry)
        self.assertIn("previous text unavailable", entry)

    async def test_embed_refresh_is_ignored(self):
        payload = SimpleNamespace(
            guild_id=123, channel_id=789, message_id=101,
            data={"embeds": []}, cached_message=None,
        )
        await self.bot.on_raw_message_edit(payload)
        self.bot.log_change.assert_not_awaited()

    async def test_second_server_is_not_logged(self):
        payload = SimpleNamespace(
            guild_id=999, channel_id=777, message_id=101,
            data={"content": "Second server"}, cached_message=None,
        )
        await self.bot.on_raw_message_edit(payload)
        self.bot.log_change.assert_not_awaited()

    async def test_channel_changes_log_only_dnd_server(self):
        channel = SimpleNamespace(
            id=789, name="lore", type="text", category=None,
            guild=SimpleNamespace(id=123),
        )
        await self.bot.on_guild_channel_create(channel)
        self.assertEqual(self.bot.log_change.await_args.args[0], 123)
        self.assertIn("Channel created", self.bot.log_change.await_args.args[1])
        self.bot.log_change.reset_mock()
        channel.guild.id = 999
        await self.bot.on_guild_channel_create(channel)
        self.bot.log_change.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
