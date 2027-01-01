import unittest
from bot import database, command, ingest, deliver, matches, render
from sources import classify, normalize, direct

P = "codex"
NOW = 1800000000
EV = ("123", "plan", NOW, "thsottiaux", "Plus", "retro", False)


class Checks(unittest.TestCase):
    def setUp(self):
        self.db = database(":memory:")
        self.addCleanup(self.db.close)
        self.sent = []
        self.cmd("/start")

    def cmd(self, text):
        return command(self.db, P, 42, text, NOW - 10)

    def sync(self, *rows):
        ingest(self.db, P, rows, NOW, "retro")
        deliver(self.db, P, "test", NOW, lambda *args: self.sent.append(args))

    def test_bootstrap(self):
        self.sync(EV)
        self.assertFalse(self.sent)
        self.assertIn("status/123", self.cmd("/history")[0])

    def test_once_and_followup(self):
        self.sync()
        self.sync(EV)
        self.sync(EV)
        self.sync(("123", "done", *EV[2:]))
        self.sync(("123", "report", *EV[2:]))
        self.assertEqual(len(self.sent), 2)

    def test_tariff(self):
        self.cmd("Тариф · Pro")
        self.sync()
        self.sync(EV)
        self.assertFalse(self.sent)
        self.assertTrue(matches(P, "Plus", "Not stated in the post."))

    def test_kinds(self):
        self.cmd("✅ 🕓 Сброс анонсирован")
        self.sync()
        self.sync(EV)
        self.assertFalse(self.sent)

    def test_pause(self):
        self.sync()
        self.cmd("/stop")
        self.sync(EV)
        self.assertFalse(self.sent)

    def test_delete_queued(self):
        self.sync()
        ingest(self.db, P, [EV], NOW, "retro")
        self.cmd("/delete")
        self.sync()
        self.assertFalse(self.sent)
        self.assertEqual(self.db.execute("select count(*) from users").fetchone()[0], 0)

    def test_history(self):
        self.sync()
        self.sync(("1", "plan", NOW - 11, *EV[3:]))
        self.assertFalse(self.sent)
        self.assertIn("МСК", render(P, EV))

    def test_source(self):
        row = dict(
            at="2026-12-30T01:37:03Z",
            label="Completed",
            source="https://x.com/thsottiaux/status/123",
        )
        self.assertEqual(normalize(P, row)[1], "done")
        self.assertIsNone(normalize("claude", row))
        for label in ("Update", "Limit update", "Rumor"):
            self.assertIsNone(normalize(P, dict(row, label=label)))

    def test_direct(self):
        def fake(url, bearer):
            self.assertIn("from%3Athsottiaux", url)
            return dict(
                meta={},
                includes={"users": [dict(id="1", username="thsottiaux")]},
                data=[
                    dict(
                        author_id="1",
                        id="3",
                        text="Today is a reset.",
                        created_at="2026-10-28T02:42:00Z",
                    )
                ],
            )

        self.assertEqual(direct(P, "test", NOW, fake)[0][1], "plan")

    def test_filter(self):
        for s in [
            "No reset today",
            "We might reset limits",
            "Reset today?",
            "Today we ship a new model",
            "We reset passwords",
            "We will not reset limits",
            "We doubled usage limits",
            "Rate limits reset automatically",
        ]:
            self.assertIsNone(classify(P, "thsottiaux", s), s)
        self.assertEqual(
            classify(
                "claude",
                "lydiahallie",
                "We've just reset weekly limits for everyone on a Claude Max plan.",
            ),
            "report",
        )
        self.assertEqual(
            classify(
                P, "thsottiaux", "We are loading a banked reset into all accounts."
            ),
            "saved",
        )
        self.assertIsNone(classify(P, "someone", "Today is a reset."))
