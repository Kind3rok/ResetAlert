import os
import sqlite3
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import setup


class SwitchTest(unittest.TestCase):
    def test_no_default_destination(self):
        for url in (
            "",
            "http://demo.example.workers.dev",
            "https://demo.example.workers.dev/test",
        ):
            with patch.object(setup, "BASE", url), patch.object(
                setup, "config"
            ) as config:
                with self.assertRaises(SystemExit):
                    setup.main("switch")
                config.assert_not_called()

    def test_move(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            old = os.getcwd()
            os.chdir(root)
            self.addCleanup(os.chdir, old)
            data = root / "data"
            data.mkdir()
            Path(".env").write_text(
                "CODEX_BOT_TOKEN=x\nCLAUDE_BOT_TOKEN=y\nADMIN_ID=7\nCHANNEL_ID=-1001234567890\n"
            )
            for p in setup.BOTS:
                db = sqlite3.connect(data / (p + ".sqlite"))
                db.executescript("""
                    create table users(chat,active,plan,kinds,joined);
                    create table prefs(chat,en);
                    create table events(id,kind,at,author,scope,origin,day);
                    create table meta(k,v);
                    create table queue(chat);
                    create table channel_posts(status);
                    create table votes(event,chat,plan,answer);
                    create table reviews(event,approved);
                    insert into meta values('retro',1800000000);
                    insert into users values(7,1,'Plus','plan',1800000000);
                    insert into prefs values(7,1);
                    insert into votes values('123',7,'Plus',1);
                """)
                db.close()
            actions = []
            hooks = {}

            def control(c, act, **kw):
                actions.append(act)
                if act == "import":
                    for p in setup.BOTS:
                        self.assertEqual(kw[p]["users"][0][-1], 1)
                        self.assertEqual(kw[p]["votes"][0][0], "123")
                return dict(imported=True, state="empty")

            def telegram(c, p, m, **kw):
                if m == "setWebhook":
                    self.assertFalse(kw["drop_pending_updates"])
                    hooks[p] = kw["url"]
                if m == "deleteWebhook":
                    hooks[p] = ""
                return dict(
                    id=7,
                    username="ResetAlertAI" if m == "getChat" else setup.BOTS[p],
                    can_post_messages=True,
                    url=hooks.get(p, ""),
                )

            with patch.object(
                setup, "BASE", "https://demo.example.workers.dev"
            ), patch.object(setup, "ROOT", root), patch.object(
                setup, "KEYS", data / "keys.json"
            ), patch.object(
                setup, "telegram", telegram
            ), patch.object(
                setup, "control", control
            ), patch.object(
                setup, "call", return_value={}
            ), patch(
                "builtins.input", return_value="да"
            ):
                setup.main("switch")
                self.assertEqual(actions, ["init", "import", "activate"])
                self.assertTrue(all(hooks.values()))
                setup.main("pause")
                self.assertFalse(any(hooks.values()))


if __name__ == "__main__":
    unittest.main()
