import os
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import bot

NOW = 1800000000
EVENT = ("123", "done", NOW, "thsottiaux", "Not stated", "retro", False)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.db = bot.database(":memory:")
        self.addCleanup(self.db.close)
        self.cmd("/start")
        bot.ingest(self.db, "codex", [], NOW - 1, "retro")
        bot.ingest(self.db, "codex", [EVENT], NOW, "retro")

    def cmd(self, text):
        return bot.command(self.db, "codex", 42, text, NOW)[0]

    def attempt(self, error=None, at=NOW):
        sender = Mock(side_effect=error)
        bot.deliver(self.db, "codex", "fake", at, sender)
        return sender

    def state(self):
        return self.db.execute("SELECT active FROM users").fetchone()[0]

    @patch.dict(os.environ, ADMIN_ID="42")
    def test_sent(self):
        message, menu = self.attempt().call_args.args[2:]
        self.assertNotIn("https", message)
        links, poll = menu["inline_keyboard"]
        self.assertIn("status/123", links[0]["url"])
        self.assertIn("retroaitracker.com", links[1]["url"])
        self.assertIn("Сбросился", self.cmd(poll[0]["callback_data"] + " yes"))
        self.assertIn("done · sent", self.cmd("/delivery"))
        self.assertNotIn("sent", bot.command(self.db, "codex", 10, "/delivery", NOW)[0])
        self.attempt().assert_not_called()

    def test_retry(self):
        self.attempt(TimeoutError())
        self.attempt(at=NOW + 59).assert_not_called()
        self.attempt(at=NOW + 60).assert_called_once()
        self.assertEqual(self.state(), 1)

    def test_400(self):
        self.attempt(HTTPError("", 400, "", {}, None))
        self.assertEqual(self.state(), 1)
        self.attempt().assert_not_called()

    def test_403(self):
        self.attempt(HTTPError("", 403, "", {}, None))
        self.assertEqual(self.state(), 0)

    def test_en(self):
        self.cmd("/en")
        self.assertIn("Reset confirmed", self.attempt().call_args.args[2])
