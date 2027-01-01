import os
import tempfile
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import bot
import votes
from publish_votes import publish

NOW = 1800000000
EID = "2138759663550452084"
USER = 987654321


class PollTests(unittest.TestCase):
    def setUp(self):
        self.db = bot.database(":memory:")
        self.addCleanup(self.db.close)
        self.event(EID, "plan", NOW - 60)

    def event(self, eid, kind, at):
        bot.ingest(
            self.db,
            "codex",
            [(eid, kind, at, "thsottiaux", "", "retro", False)],
            NOW,
            "retro",
        )

    def cmd(self, cmd, chat=USER):
        return bot.command(self.db, "codex", chat, cmd, NOW)

    def poll(self):
        return votes.summary(self.db, "codex", NOW)

    def test_from_web(self):
        _, kb = self.cmd("/start vote_" + EID + "_yes")
        plus = kb["inline_keyboard"][0][1]
        self.assertEqual(plus["text"], "Plus")
        self.assertLessEqual(len(plus["callback_data"].encode()), 64)
        self.assertEqual(self.poll()["plans"], {})
        for _ in range(2):
            self.cmd(plus["callback_data"])
        self.assertEqual(self.poll()["plans"], {"Plus": [1, 0]})
        self.assertFalse(self.db.execute("select * from users").fetchall())

    def test_change_plan_and_answer(self):
        self.cmd("/vote " + EID + " yes Plus")
        self.cmd("/vote " + EID + " no Pro")
        self.cmd("/vote " + EID + " yes Pro", 123)
        self.assertEqual(self.poll()["plans"], {"Pro": [1, 1]})
        self.cmd("/delete")
        self.assertEqual(self.poll()["plans"], {"Pro": [1, 0]})
        self.cmd("/unvote", 123)
        self.assertFalse(self.poll()["plans"])

    def test_invalid(self):
        self.cmd("/vote " + EID + " yes Fake")
        self.cmd("/vote 111 yes Plus")
        self.assertFalse(self.poll()["plans"])
        self.assertIsNone(votes.current(self.db, NOW + votes.WINDOW))

    def test_switch(self):
        self.event("999", "plan", NOW - 3)
        self.cmd("/vote " + EID + " yes Plus")
        self.assertFalse(self.poll()["plans"])
        self.event("888", "done", NOW)
        self.assertEqual(self.poll()["event"], "999")
        self.assertIsNone(votes.current(self.db, NOW + votes.AFTER))

    def test_keep_answers(self):
        self.cmd("/vote " + EID + " yes Plus")
        self.event("888", "done", NOW)
        self.assertEqual(self.poll()["plans"], {"Plus": [1, 0]})
        self.assertEqual(votes.current(self.db, NOW + votes.AFTER - 1)[0], EID)

    def test_standalone(self):
        self.db.execute("DELETE FROM events")
        self.event("777", "report", NOW)
        self.assertEqual(self.poll()["event"], "777")
        self.assertIsNone(votes.current(self.db, NOW + votes.AFTER))

    @patch.dict(os.environ, ADMIN_ID="42")
    def test_review(self):
        cmd = "/review " + EID
        self.cmd(cmd + " yes")
        self.assertFalse(self.poll()["admin"])
        self.cmd(cmd + " yes", 42)
        self.assertTrue(self.poll()["admin"])
        self.assertIn("администратором", self.cmd("/results")[0])
        self.assertFalse(
            self.db.execute("select * from events where kind='done'").fetchall()
        )
        self.cmd(cmd + " no", 42)
        self.assertFalse(self.poll()["admin"])

    def test_aggregate_branch(self):
        with tempfile.TemporaryDirectory() as repo:

            def git(*args):
                return subprocess.check_output(
                    ["git", *args], cwd=repo, text=True
                ).strip()

            git("init", "--bare", "-q")
            self.cmd("/vote " + EID + " yes Plus")

            def sync():
                publish({"codex": self.poll()}, Path(repo).as_uri())
                return git("rev-parse", "resetalert-data")

            a = sync()
            self.assertEqual(sync(), a)
            self.cmd("/vote " + EID + " no Plus")
            self.assertNotEqual(sync(), a)
            self.assertEqual(
                git("ls-tree", "--name-only", "resetalert-data"), "votes.json"
            )
            data = git("show", "resetalert-data:votes.json")
            self.assertNotIn(str(USER), data)
            self.assertEqual(
                json.loads(data)["polls"]["codex"]["plans"]["Plus"], [0, 1]
            )
