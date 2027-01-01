"""Run from the ResetAlert checkout. Never prints Telegram tokens."""

import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import urllib.request
from urllib.error import HTTPError
from pathlib import Path
from contextlib import closing
from backup import backup

BASE = os.environ.get("RESET_WORKER_URL", "").rstrip("/")
BOTS = {"codex": "GPTResetAlertsBot", "claude": "ClaudeResetAlertsBot"}
ROOT = Path.cwd()
KEYS = ROOT / "data" / "cloud-keys.json"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def call(url, body=None, key=None):
    headers = {"Content-Type": "application/json", "User-Agent": "ResetAlert/2.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(url, data, headers)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as resp:
        return json.load(resp)


def config():
    if not (ROOT / ".env").exists() or not (ROOT / "data").is_dir():
        sys.exit("Запусти из папки проекта ResetWatch-1.1.")
    env = dict(
        s.split("=", 1) for s in Path(".env").read_text().splitlines() if "=" in s
    )
    if env.get("X_BEARER_TOKEN"):
        sys.exit(
            "Включён прямой X API. Эта сборка поддерживает только Retro AI Tracker."
        )
    if not KEYS.exists():
        with KEYS.open("x") as f:
            json.dump({k: secrets.token_hex(32) for k in ["key", *BOTS]}, f)
    keys = json.loads(KEYS.read_text())
    c = dict(admin=env["ADMIN_ID"], channel=env["CHANNEL_ID"], key=keys["key"])
    if not c["admin"].isdigit() or not re.fullmatch(r"-100\d+", c["channel"]):
        sys.exit("Проверь ADMIN_ID и CHANNEL_ID в .env.")
    for p, name in BOTS.items():
        c[p] = dict(token=env[p.upper() + "_BOT_TOKEN"], name=name, secret=keys[p])
    return c


def telegram(c, p, method, **body):
    result = call("https://api.telegram.org/bot" + c[p]["token"] + "/" + method, body)
    if not result.get("ok"):
        raise ValueError("telegram")
    return result["result"]


def control(c, action, **kw):
    return call(BASE + "/control", dict(action=action, **kw), c["key"])


def check(c):
    for p, name in BOTS.items():
        me = telegram(c, p, "getMe")
        if me["username"].lower() != name.lower():
            sys.exit("Имя бота не совпадает с проектом.")
        hook = telegram(c, p, "getWebhookInfo")["url"]
        if hook and hook != BASE + "/tg/" + p:
            sys.exit("У бота другое подключение. Переключение отменено.")
        if p == "codex":
            channel = telegram(c, p, "getChat", chat_id=c["channel"])
            rights = telegram(
                c, p, "getChatMember", chat_id=c["channel"], user_id=me["id"]
            )
            if channel.get("username", "").lower() != "resetalertai" or not rights.get(
                "can_post_messages"
            ):
                sys.exit("Проверь права в @ResetAlertAI.")
        print("@" + name, "OK")


def snapshot(folder, p):
    with closing(sqlite3.connect(folder / (p + ".sqlite"))) as db:

        def rows(q):
            return db.execute(q).fetchall()

        if rows("SELECT 1 FROM queue LIMIT 1") or rows(
            "SELECT 1 FROM channel_posts WHERE status IN ('pending','sending') LIMIT 1"
        ):
            sys.exit(
                "Очередь не пуста. Проверь /delivery и /channel на Mac перед переносом."
            )
        users = rows("""SELECT u.chat,u.active,u.plan,u.kinds,u.joined,coalesce(l.en,0)
                      FROM users u LEFT JOIN prefs l USING(chat)""")
        users += rows("""SELECT chat,0,'Все','plan report done saved',0,en FROM prefs
                         WHERE chat NOT IN (SELECT chat FROM users)""")
        ts = rows("SELECT v FROM meta WHERE k='retro'")
        if not ts:
            sys.exit("Нет первой синхронизации " + p)
        return dict(
            users=users,
            events=rows("SELECT * FROM events"),
            votes=rows("SELECT * FROM votes"),
            reviews=rows("SELECT * FROM reviews"),
            since=max(int(time.time()) - 86400, ts[0][0] - 3600),
        )


def main(action):
    os.umask(0o077)
    if action == "code":
        text = Path(__file__).with_name("worker.mjs").read_bytes()
        subprocess.run(["pbcopy"], input=text, check=True)
        print("Код Worker скопирован. Вставь в Edit code и нажми Deploy.")
        return
    if action == "clear":
        subprocess.run(["pbcopy"], input=b"", check=True)
        return
    if action not in ("secret", "check", "switch", "pause"):
        sys.exit("code | secret | clear | check | switch | pause")
    if not re.fullmatch(r"https://[a-z0-9-]+[.][a-z0-9-]+[.]workers[.]dev", BASE):
        sys.exit("Укажите собственный HTTPS-адрес Worker в RESET_WORKER_URL.")
    c = config()
    if action == "secret":
        check(c)
        subprocess.run(["pbcopy"], input=json.dumps(c).encode(), check=True)
        print(
            "Секрет скопирован. Вставь только в Secret RESET_CONFIG. Затем выполни clear."
        )
        return
    if action == "check":
        check(c)
        print(control(c, "init"))
        return
    if action == "pause":
        control(c, "pause")
        for p in BOTS:
            if telegram(c, p, "getWebhookInfo")["url"] == BASE + "/tg/" + p:
                telegram(c, p, "deleteWebhook", drop_pending_updates=False)
        print("Облако на паузе. Локальные данные соответствуют моменту переноса.")
        return
    check(c)
    state = control(c, "init")["state"]
    if state == "live":
        print("Уже включено", call(BASE))
        return
    if state not in ("empty", "ready"):
        sys.exit("Сначала проверь состояние облачной базы.")
    if (
        input(
            "Оба локальных бота остановлены? Перенести ID чатов, настройки, голоса и историю в D1 и включить Telegram? [да/нет] "
        )
        .strip()
        .lower()
        != "да"
    ):
        return
    if state == "empty":
        folder = backup(ROOT)
        payload = {p: snapshot(folder, p) for p in BOTS}
        if not control(c, "import", **payload).get("imported"):
            sys.exit("Импорт не подтверждён.")
        print("Импорт завершён. Копии сохранены в", folder)
    for p in BOTS:
        url = BASE + "/tg/" + p
        telegram(
            c,
            p,
            "setWebhook",
            url=url,
            secret_token=c[p]["secret"],
            max_connections=1,
            allowed_updates=["message", "callback_query"],
            drop_pending_updates=False,
        )
        if telegram(c, p, "getWebhookInfo")["url"] != url:
            sys.exit("Webhook не подтверждён. Повтори switch.")
        print(p, "webhook OK")
    control(c, "activate")
    print(call(BASE))


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) == 2 else "")
    except HTTPError as e:
        sys.exit(
            "HTTP "
            + str(e.code)
            + ". Проверь настройки. При незавершённом переключении повтори switch или выполни pause."
        )
    except Exception as exc:
        sys.exit(
            "Ошибка "
            + type(exc).__name__
            + ". Не отправляй .env или содержимое буфера. Проверь папку и подключение."
        )
