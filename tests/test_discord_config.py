import os
import unittest
from unittest.mock import patch

from discord_config import changelog_channels, guild_ids, write_guild_id


class ConfigTests(unittest.TestCase):
    def test_multiple_read_guilds_one_write_guild_and_changelog(self):
        with patch.dict(os.environ, {
            "DISCORD_GUILD_IDS": "123,456",
            "DISCORD_WRITE_GUILD_ID": "123",
            "DISCORD_CHANGELOG_CHANNEL_ID": "789",
        }, clear=True):
            self.assertEqual(guild_ids(), ("123", "456"))
            self.assertEqual(write_guild_id(guild_ids()), "123")
            self.assertEqual(changelog_channels(guild_ids()), {123: 789})

    def test_missing_changelog_and_unlisted_write_guild_are_rejected(self):
        with patch.dict(os.environ, {
            "DISCORD_WRITE_GUILD_ID": "999",
        }, clear=True):
            with self.assertRaises(ValueError):
                changelog_channels(("123", "456"))
            with self.assertRaises(ValueError):
                write_guild_id(("123", "456"))
