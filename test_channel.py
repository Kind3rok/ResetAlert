import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.error import HTTPError

import bot
import channel

NOW = 1800000000
DEST = -1001234567890
PLAN = ("123", "plan", NOW, "thsottiaux", "Plus", "retro", False)
DONE = ("456", "done", NOW+1, "thsottiaux", "", "retro", False)


@patch.dict(os.environ, CHANNEL_ID=str(DEST), CHANNEL_SINCE=str(NOW),
            CHANNEL_CODEX_BOT="GPTResetAlertsBot", CHANNEL_CLAUDE_BOT="ClaudeResetAlertsBot",
            ADMIN_ID="42")
class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.db = bot.database(":memory:")
        self.addCleanup(self.db.close)
        self.send = Mock()
        self.p = "codex"

    def feed(self, *rows):
        bot.ingest(self.db, self.p, rows, NOW+1, "retro")

    def run_post(self, now=NOW+1):
        channel.deliver(self.db, self.p, "fake", now, self.send, bot.render)

    def test_skip(self):
        self.feed(PLAN)
        self.feed(("789","done",NOW-1,*PLAN[3:]), ("777","done",NOW,*PLAN[3:6],True))
        bot.command(self.db, self.p, 42, "/test", NOW)
        bot.command(self.db, self.p, 42, "/announce private", NOW)
        self.run_post()
        self.send.assert_not_called()

    def test_once_and_vote(self):
        self.feed()
        self.feed(PLAN)
        self.run_post()
        self.feed(PLAN)
        self.run_post()
        self.send.assert_called_once()
        self.feed(DONE)
        self.run_post()
        _, target, body, menu = self.send.call_args.args
        self.assertEqual(target, DEST)
        self.assertIn("подтверждён", body)
        url = menu["inline_keyboard"][0][0]["url"]
        self.assertEqual(url,"https://t.me/GPTResetAlertsBot?start=vote_123_yes")
        _, kb = bot.command(self.db, self.p, 7, "/start " + url.split("=")[1], NOW+1)
        bot.command(self.db, self.p, 7, kb["inline_keyboard"][0][1]["callback_data"], NOW+1)
        self.assertEqual(channel.votes.summary(self.db,self.p,NOW+1)["plans"],{"Plus":[1,0]})
        self.assertIn("sent 2",bot.command(self.db,self.p,42,"/channel",NOW+1)[0])

    def test_claude(self):
        self.p = "claude"
        self.feed()
        self.feed(("444","report",NOW,"ClaudeDevs","Max","retro",False))
        self.run_post()
        self.assertIn("ClaudeResetAlertsBot?start=vote_444_no",str(self.send.call_args))

    def test_disabled(self):
        self.feed()
        os.environ.pop("CHANNEL_ID")
        self.feed(PLAN)
        self.run_post()
        self.send.assert_not_called()
        self.assertFalse(self.db.execute("SELECT * FROM channel_posts").fetchall())

    def test_unknown(self):
        self.feed()
        self.feed(PLAN)
        self.send.side_effect = TimeoutError()
        self.run_post()
        self.run_post(NOW+500)
        self.send.assert_called_once()
        self.assertIn("unknown", channel.status(self.db))

    def test_rate_limit(self):
        self.feed()
        self.feed(PLAN)
        self.send.side_effect = [HTTPError("",429,"",{},None),None]
        self.run_post()
        self.run_post(NOW+10)
        self.send.assert_called_once()
        self.run_post(NOW+62)
        self.assertIn("sent 1",channel.status(self.db))

    def test_setup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/".env"
            original = "CODEX_BOT_TOKEN=x\nCLAUDE_BOT_TOKEN=y\nPUBLISH_VOTES=1\n"
            path.write_text(original)
            api = Mock(side_effect=[dict(id=DEST,type="channel",title="Demo"),
                dict(id=1,username="DemoBot"),dict(can_post_messages=True),
                dict(id=2,username="DemoCBot")])
            with patch.object(channel,"Path",lambda name: Path(folder)/name), patch("builtins.print"):
                with patch("builtins.input",side_effect=["@demochannel","да"]):
                    channel.configure(api)
                self.assertIn("CHANNEL_ID="+str(DEST),path.read_text())
                self.assertIn("CHANNEL_CLAUDE_BOT=DemoCBot",path.read_text())
                with patch("builtins.input",return_value="off"):
                    channel.configure(api)
                self.assertEqual(path.read_text(), original)
            self.assertFalse(any(c.args[1] == "sendMessage" for c in api.call_args_list))
