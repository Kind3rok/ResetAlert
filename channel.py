"""One shared public feed. Only normalized source events enter this outbox."""

import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError

import votes

SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_posts(
    id TEXT, kind TEXT, target INTEGER, due INTEGER, status TEXT,
    PRIMARY KEY(id,kind,target));
"""
SITE = "https://kind3rok.github.io/ResetAlert/"


def target():
    value = os.getenv("CHANNEL_ID", "")
    return int(value) if re.fullmatch(r"-100[0-9]{5,16}", value) else None


def enqueue(db, event):
    dest = target()
    if dest is None:
        return
    eid, kind, at, _, _, _, day = event
    if day or kind not in ("plan", "done", "report", "saved"):
        return
    if at < int(os.environ.get("CHANNEL_SINCE", "0")):
        return
    db.execute("INSERT OR IGNORE INTO channel_posts VALUES(?,?,?,?,'pending')",
               (eid, kind, dest, at))


def post(db, p, ev, now, render):
    eid, kind, _, author, scope, origin, _ = ev
    parts = render(p, ev).splitlines()
    lines = [parts[0], "🕒 " + parts[1]]
    if scope and not scope.startswith(("Eligibility", "Not stated")):
        lines.append(parts[2])
    else:
        lines.append("Тарифы не указаны")
    buttons = [[dict(text="Источник ↗", url=f"https://x.com/{author}/status/{eid}"),
                dict(text="Сайт", url=SITE)]]
    if origin == "retro":
        lines.append("По данным Retro AI Tracker · адаптация · CC BY 4.0")
        buttons.append([dict(text="Retro AI Tracker ↗",
                             url=f"https://retroaitracker.com/{p}-resets")])
    poll = votes.current(db, now)
    last = db.execute("""SELECT id,kind FROM events WHERE day=0 AND at<=?
        AND kind IN ('plan','done','report')
        ORDER BY at DESC,kind='plan' ASC,id DESC LIMIT 1""", (now,)).fetchone()
    if poll and last == (eid, kind):
        name = os.environ["CHANNEL_" + p.upper() + "_BOT"]
        url = f"https://t.me/{name}?start=vote_{poll[0]}_"
        lines.append("\nУ тебя обновился лимит? Выбери ответ, затем тариф в боте.")
        buttons.insert(0, [dict(text="✅ Сбросился", url=url+"yes"),
                           dict(text="⏳ Пока нет", url=url+"no")])
    return "\n".join(lines), {"inline_keyboard": buttons}


def status(db):
    dest = target()
    if not dest:
        return "Канал отключён."
    rows = db.execute("""SELECT status, count(*) FROM channel_posts
        WHERE target=? GROUP BY status""", (dest,)).fetchall()
    return "Канал подключён. " + (" · ".join(f"{k} {v}" for k,v in rows)
                                  or "Публикаций пока нет.")


def deliver(db, p, token, now, sender, render):
    dest = target()
    if not dest:
        return
    ev = db.execute("""SELECT e.* FROM channel_posts c JOIN events e USING(id,kind)
        WHERE c.target=? AND c.status='pending' AND c.due<=?
        ORDER BY e.at LIMIT 1""", (dest, now)).fetchone()
    if not ev:
        return
    key = (*ev[:2], dest)
    def mark(state, due=now, previous="sending"):
        with db:
            return db.execute("""UPDATE channel_posts SET status=?,due=?
                WHERE id=? AND kind=? AND target=? AND status=?""",
                (state, due, *key, previous)).rowcount

    if ev[2] < max(now - 86400, int(os.environ["CHANNEL_SINCE"])):
        mark("expired", previous="pending")
        return
    body, menu = post(db, p, ev, now, render)
    if not mark("sending", previous="pending"):
        return
    # A timeout may happen after Telegram has accepted a public post.
    # Retry only explicit rate-limit rejections, never ambiguous sends.
    try:
        sender(token, dest, body, menu)
    except HTTPError as exc:
        if exc.code == 429:
            try:
                delay = max(1, int(json.load(exc.fp)["parameters"]["retry_after"]) + 1)
            except Exception:
                delay = 60
            mark("pending", now + delay)
        else:
            mark(f"HTTP {exc.code}")
    except Exception:
        mark("unknown")
    else:
        mark("sent")


def configure(api):
    path = Path(".env")
    lines = path.read_text().splitlines()
    settings = dict(line.split("=", 1) for line in lines if "=" in line)
    handle = input("Публичный канал (@username или off для отключения) ").strip()
    keys = {"CHANNEL_ID", "CHANNEL_SINCE", "CHANNEL_CLAUDE_BOT", "CHANNEL_CODEX_BOT"}
    updates = {}
    if handle != "off":
        if not re.fullmatch(r"@[a-zA-Z0-9_]{5,32}", handle):
            raise SystemExit("Введи @username канала.")
        try:
            token = settings["CODEX_BOT_TOKEN"]
            info = api(token, "getChat", chat_id=handle)
            if info["type"] != "channel":
                raise SystemExit("Нужен канал Telegram.")
            for name in ("CODEX", "CLAUDE"):
                me = api(settings[name + "_BOT_TOKEN"], "getMe")
                updates["CHANNEL_" + name + "_BOT"] = me["username"]
                if name == "CODEX":
                    member = api(token, "getChatMember", chat_id=info["id"], user_id=me["id"])
                    if not member.get("can_post_messages"):
                        raise SystemExit("Разреши @" + me["username"] + " публиковать сообщения.")
        except Exception:
            raise SystemExit("Проверь сеть, название канала, токены и права бота. Настройки сохранены без изменений.") from None
        print(info["title"], handle, "· публикации от @" + updates["CHANNEL_CODEX_BOT"])
        if input("Включить автоматические публикации новых событий? [да/нет] ").lower().strip() != "да":
            return
        updates.update(CHANNEL_ID=str(info["id"]), CHANNEL_SINCE=str(int(time.time())))
    kept = [line for line in lines if line.split("=",1)[0].strip() not in keys]
    temp = Path(".env.channel.tmp")
    with temp.open("x") as out:
        out.write("\n".join(kept + [f"{k}={v}" for k,v in updates.items()]) + "\n")
    os.replace(temp, path)
    print("Канал настроен." if updates else "Канал отключён.")


if __name__ == "__main__":
    import bot
    os.umask(0o077)
    configure(bot.telegram)
