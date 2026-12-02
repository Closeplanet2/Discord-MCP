import os
import unittest
from unittest.mock import patch

import httpx

os.environ.setdefault("DISCORD_BOT_TOKEN", "test-token")
os.environ.setdefault("DISCORD_GUILD_ID", "123")
os.environ.setdefault("DISCORD_GUILD_IDS", "123")
os.environ.setdefault("DISCORD_WRITE_GUILD_ID", os.environ["DISCORD_GUILD_ID"])

import server


def message(content="Hello"):
    return {
        "id": "22",
        "channel_id": "11",
        "author": {"id": "99", "username": "bot"},
        "timestamp": "2026-01-01T00:00:00Z",
        "content": content,
    }


class MessageToolsTest(unittest.TestCase):
    def setUp(self):
        self.get_patch = patch.object(server, "get", side_effect=self.fake_get)
        self.request_patch = patch.object(server, "request", return_value=message())
        self.get_mock = self.get_patch.start()
        self.request_mock = self.request_patch.start()
        self.addCleanup(self.get_patch.stop)
        self.addCleanup(self.request_patch.stop)

    def fake_get(self, path, params=None):
        if path == "/channels/11":
            return {"id": "11", "guild_id": server.GUILD_ID, "type": 0}
        if path == "/channels/12":
            return {"id": "12", "guild_id": "another-guild", "type": 0}
        if path == "/channels/13":
            return {"id": "13", "guild_id": server.GUILD_ID, "type": 5}
        if path == "/channels/14":
            return {"id": "14", "guild_id": "456", "type": 0}
        if path == "/applications/@me":
            return {"flags": 1 << 19}
        if path == "/users/@me":
            return {"id": "99"}
        if path == "/channels/11/permissions/member/99":
            return {"permissions": str((1 << 10) | (1 << 11) | (1 << 16))}
        if path == "/channels/11/messages/22":
            return message()
        if path == "/channels/14/messages/22":
            return {**message(), "channel_id": "14"}
        if path == "/channels/11/messages/22/reactions/%F0%9F%90%89":
            return [{"id": "7", "username": "player"}]
        if path == "/channels/11/messages/pins":
            return {"items": [{"pinned_at": "2026-01-01T00:00:00Z", "message": message()}], "has_more": False}
        raise AssertionError(f"Unexpected GET: {path}")

    def test_send_reply_disables_mentions_by_default(self):
        result = server.send_message("11", "Hello <@7>", reply_to="22")
        self.assertEqual(result["id"], "22")
        self.request_mock.assert_called_once_with(
            "POST", "/channels/11/messages",
            data={
                "content": "Hello <@7>",
                "allowed_mentions": {"parse": [], "replied_user": False},
                "message_reference": {
                    "message_id": "22", "channel_id": "11",
                    "guild_id": server.GUILD_ID, "fail_if_not_exists": True,
                },
            },
        )

    def test_send_embed_and_explicit_mentions(self):
        server.send_message("11", embeds=[{"title": "Lore"}], allow_mentions=True)
        self.assertEqual(self.request_mock.call_args.kwargs["data"]["embeds"], [{"title": "Lore"}])
        self.assertEqual(self.request_mock.call_args.kwargs["data"]["allowed_mentions"]["parse"], ["users", "roles", "everyone"])

    def test_edit_message(self):
        server.edit_message("11", "22", content="Revised")
        self.request_mock.assert_called_once_with(
            "PATCH", "/channels/11/messages/22",
            data={"allowed_mentions": {"parse": [], "replied_user": False}, "content": "Revised"},
        )

    def test_delete_and_bulk_delete(self):
        server.delete_message("11", "22")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/22")
        self.request_mock.reset_mock()
        server.bulk_delete_messages("11", ["22", "23"])
        self.request_mock.assert_called_once_with(
            "POST", "/channels/11/messages/bulk-delete", data={"messages": ["22", "23"]}
        )

    def test_reaction_routes_encode_unicode(self):
        server.add_reaction("11", "22", "🐉")
        self.request_mock.assert_called_with("PUT", "/channels/11/messages/22/reactions/%F0%9F%90%89/@me")
        server.remove_reaction("11", "22", "🐉")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/22/reactions/%F0%9F%90%89/@me")
        server.remove_reaction("11", "22", "🐉", user_id="7")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/22/reactions/%F0%9F%90%89/7")
        server.clear_reactions("11", "22", "🐉")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/22/reactions/%F0%9F%90%89")
        server.clear_reactions("11", "22")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/22/reactions")
        self.assertEqual(server.list_reactions("11", "22", "🐉")[0]["id"], "7")

    def test_pins_and_crosspost(self):
        self.assertEqual(server.list_pins("11")["items"][0]["message"]["id"], "22")
        server.pin_message("11", "22")
        self.request_mock.assert_called_with("PUT", "/channels/11/messages/pins/22")
        server.unpin_message("11", "22")
        self.request_mock.assert_called_with("DELETE", "/channels/11/messages/pins/22")
        server.crosspost_message("13", "22")
        self.request_mock.assert_called_with("POST", "/channels/13/messages/22/crosspost")

    def test_read_one_message(self):
        self.assertEqual(server.get_message("11", "22")["content"], "Hello")

    def test_message_permissions(self):
        result = server.message_permissions("11")
        self.assertTrue(result["permissions"]["send_messages"])
        self.assertFalse(result["permissions"]["manage_messages"])

    def test_rejects_other_guild_and_invalid_ids(self):
        with self.assertRaises(ValueError):
            server.send_message("12", "No")
        with self.assertRaises(ValueError):
            server.delete_message("11", "../22")
        with self.assertRaises(ValueError):
            server.bulk_delete_messages("11", ["22", "22"])
        self.request_mock.assert_not_called()

    def test_second_server_is_read_only(self):
        with patch.object(server, "GUILD_IDS", (server.GUILD_ID, "456")):
            result = server.get_message("14", "22")
            self.assertIn("/456/14/22", result["url"])
            mutations = [
                lambda: server.send_message("14", "No"),
                lambda: server.edit_message("14", "22", content="No"),
                lambda: server.delete_message("14", "22"),
                lambda: server.bulk_delete_messages("14", ["22", "23"]),
                lambda: server.crosspost_message("14", "22"),
                lambda: server.add_reaction("14", "22", "🐉"),
                lambda: server.remove_reaction("14", "22", "🐉"),
                lambda: server.clear_reactions("14", "22"),
                lambda: server.pin_message("14", "22"),
                lambda: server.unpin_message("14", "22"),
            ]
            for mutate in mutations:
                with self.assertRaises(ValueError):
                    mutate()
            self.request_mock.assert_not_called()
            with self.assertRaises(ValueError):
                server.list_channels()
            with self.assertRaises(ValueError):
                server.list_channels("999")


class HttpRequestTest(unittest.TestCase):
    def test_no_content_response(self):
        response = httpx.Response(204, request=httpx.Request("DELETE", "https://discord.com"))
        with patch("server.httpx.request", return_value=response) as call:
            self.assertIsNone(server.request("DELETE", "/channels/11/messages/22"))
            self.assertEqual(call.call_args.args[:2], ("DELETE", server.BASE + "/channels/11/messages/22"))

    def test_rate_limit_retry(self):
        url = "https://discord.com"
        limited = httpx.Response(429, json={"retry_after": 0}, request=httpx.Request("GET", url))
        success = httpx.Response(200, json={"ok": True}, request=httpx.Request("GET", url))
        with patch("server.httpx.request", side_effect=[limited, success]) as call, patch("server.time.sleep"):
            self.assertEqual(server.request("GET", "/test"), {"ok": True})
            self.assertEqual(call.call_count, 2)


if __name__ == "__main__":
    unittest.main()
