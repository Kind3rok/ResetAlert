import os, unittest
from unittest.mock import patch
from sources import stamp
from bot import database, command, ingest, deliver, date, matches
from extras import deadline, schedule


class TestNew(unittest.TestCase):
    def setUp(self):
        self.db = database(":memory:")
        self.addCleanup(self.db.close)
        self.now = stamp("2026-12-31T22:10:00Z")
        self.p = "codex"
        self.cmd("/start")
        self.sent = []

    def cmd(self, text, chat=1):
        return command(self.db, self.p, chat, text, self.now)

    def run_queue(self, at):
        deliver(self.db, self.p, "fake", at, lambda *a: self.sent.append(a[-1]))

    def test_clock(self):
        when = deadline("5pm PST", self.now)
        self.assertIn("01.01.2027 · 04:00", date(when))
        self.assertIsNone(deadline("5pm PST?", self.now))
        self.assertIsNone(deadline("5pm", self.now))

    def test_thread(self):
        ingest(
            self.db,
            self.p,
            [("1", "plan", self.now, "thsottiaux", "", "retro", False)],
            self.now,
            "retro",
        )
        post = dict(
            id="2",
            text="5pm PST",
            conversation_id="1",
            created_at="2026-12-31T22:11:00Z",
            referenced_tweets=[dict(type="replied_to", id="3")],
        )

        def check(author):
            schedule(self.db, self.p, [(post, author)], self.now + 120, date, matches)

        check("someone")
        self.assertEqual(self.db.execute("select count(*) from queue").fetchone()[0], 0)
        check("thsottiaux")
        check("thsottiaux")
        when = deadline(post["text"], self.now)
        for t in (self.now + 121, when - 1800, when - 300):
            self.run_queue(t)
        self.assertEqual(len(self.sent), 3)
        self.assertIn("04:00", self.sent[0])

    def test_english(self):
        self.cmd("/en")
        self.assertIn("Plan:", self.cmd("/settings")[0])
        self.assertIn("Private", self.cmd("/test")[0])
        self.assertIn("Тест", self.cmd("/test", 2)[0])
        self.run_queue(self.now)
        self.assertFalse(self.sent)

    @patch.dict(os.environ, ADMIN_ID="1")
    def test_owner(self):
        self.assertNotIn("/confirm", self.cmd("/announce hi", 2)[0])
        confirm = self.cmd("/announce sample")[0].splitlines()[-1]
        self.run_queue(self.now)
        self.assertEqual(self.sent, [])
        self.cmd(confirm)
        self.cmd(confirm)
        self.run_queue(self.now)
        self.assertEqual(len(self.sent), 1)
