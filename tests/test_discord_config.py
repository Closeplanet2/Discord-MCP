import os
import unittest
from unittest.mock import patch

from discord_config import changelog_channels, guild_ids


class ConfigTests(unittest.TestCase):
    def test_multiple_guilds_and_changelogs(self):
        with patch.dict(os.environ, {
            "DISCORD_GUILD_IDS": "123,456",
            "DISCORD_CHANGELOG_CHANNEL_IDS": "123:789,456:999",
        }):
            self.assertEqual(guild_ids(), ("123", "456"))
            self.assertEqual(changelog_channels(guild_ids()), {123: 789, 456: 999})

    def test_missing_changelog_is_rejected(self):
        with patch.dict(os.environ, {
            "DISCORD_CHANGELOG_CHANNEL_IDS": "123:789",
        }):
            with self.assertRaises(ValueError):
                changelog_channels(("123", "456"))
