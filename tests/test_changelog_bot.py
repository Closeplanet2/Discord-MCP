import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import patch

os.environ.setdefault("DISCORD_BOT_TOKEN", "test-token")
os.environ.setdefault("DISCORD_GUILD_ID", "123")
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

    async def test_second_server_routes_to_its_own_changelog(self):
        with patch.object(changelog_bot, "CHANGELOG_CHANNELS", {123: 456, 999: 888}):
            payload = SimpleNamespace(
                guild_id=999, channel_id=777, message_id=101,
                data={"content": "Second server"}, cached_message=None,
            )
            await self.bot.on_raw_message_edit(payload)
        guild_id, entry = self.bot.log_change.await_args.args
        self.assertEqual(guild_id, 999)
        self.assertIn("/999/777/101", entry)


if __name__ == "__main__":
    unittest.main()
