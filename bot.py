"""One independent SQLite store per Telegram bot."""

import channel
import extras
import votes
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError

from sources import AUTHORS, PLANS, direct, request, tracker

NAMES = {"codex": "ChatGPT / Codex", "claude": "Claude"}
TYPES = {
    "plan": "🕓 Сброс анонсирован",
    "report": "📣 Сообщили о сбросе",
    "done": "✅ Сброс подтверждён",
    "saved": "🎟 Разовый сброс для активации",
}
MSK = timezone(timedelta(hours=3))
ALL = "Все"
MENU = [
    ["🕓 Последнее", "📋 История"],
    ["⚙ Настройки", "🔎 Источники"],
    ["🔕 Пауза", "🔔 Включить"],
]


def date(at, day=False):
    dt = datetime.fromtimestamp(at, timezone.utc if day else MSK)
    return dt.strftime("%d.%m.%Y UTC" if day else "%d.%m.%Y · %H:%M МСК")


def render(p, event):
    eid, kind, at, author, scope, origin, day = event
    audience = (
        scope
        if scope and not scope.startswith(("Not stated", "Eligibility"))
        else "см. оригинал"
    )
    audience = {
        "all": "все",
        "affected users": "затронутые пользователи",
        "All paid accounts": "платные аккаунты",
        "All paid ChatGPT accounts": "платные аккаунты ChatGPT",
    }.get(audience, audience)
    credit = (
        "\nДанные в адаптации • Retro AI Tracker, https://retroaitracker.com/"
        + p
        + "-resets (CC BY 4.0)"
        if origin == "retro"
        else ""
    )
    return (
        f"{TYPES[kind]} · {NAMES[p]}\n{date(at, day)}\n"
        f"Кому: {audience}\nhttps://x.com/{author}/status/{eid}{credit}"
    )


def matches(p, plan, scope):
    known = [x for x in PLANS[p] if re.search(r"\b" + x + r"\b", scope, re.I)]
    return plan == ALL or not known or plan in known or scope.startswith("Not stated")


def database(path):
    db = sqlite3.connect(path, timeout=15)
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS deliveries(at INTEGER,kind TEXT,status TEXT);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER);
    CREATE TABLE IF NOT EXISTS events(id TEXT,kind TEXT,at INTEGER,author TEXT,scope TEXT,
        origin TEXT,day INTEGER,PRIMARY KEY(id,kind));
    CREATE TABLE IF NOT EXISTS users(chat INTEGER PRIMARY KEY,active INTEGER DEFAULT 1,
        plan TEXT DEFAULT 'Все',kinds TEXT DEFAULT 'plan report done saved',joined INTEGER);
    CREATE TABLE IF NOT EXISTS queue(chat INTEGER,id TEXT,kind TEXT,due INTEGER DEFAULT 0,
        PRIMARY KEY(chat,id,kind));
    """)
    db.executescript(extras.SCHEMA)
    db.executescript(votes.SCHEMA)
    db.executescript(channel.SCHEMA)
    return db


def get(db, key):
    return (db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone() or (0,))[0]


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))


def ingest(db, p, events, now, origin):
    with db:
        initial = not get(db, origin)
        for ev in sorted(events, key=lambda x: x[2]):
            eid, kind, at, _, scope, _, day = ev
            if at > now + 120:
                continue
            if kind in ("report", "done"):
                prev = db.execute(
                    "SELECT kind FROM events WHERE id=? AND kind IN ('report','done')",
                    (eid,),
                ).fetchone()
                if prev:
                    continue
            if not db.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?)", ev
            ).rowcount:
                continue
            if initial or day or at < now - 86400:
                continue
            channel.enqueue(db, ev)
            for chat, plan, kinds in db.execute(
                "SELECT chat,plan,kinds FROM users WHERE active AND joined<=?", (at,)
            ):
                if kind in kinds.split() and matches(p, plan, scope):
                    db.execute(
                        "INSERT OR IGNORE INTO queue(chat,id,kind) VALUES(?,?,?)",
                        (chat, eid, kind),
                    )
        put(db, origin, now)


EN_MENU = [
    ["/latest", "/history"],
    ["/settings", "/sources"],
    ["/stop", "/start"],
    ["/test", "/ru"],
]
EN_TYPES = {
    "plan": "🕓 Reset announced",
    "done": "✅ Reset confirmed",
    "report": "📣 Reset reported",
    "saved": "🎟 Banked reset",
}


def display(db, p, chat, ev):
    if not extras.english(db, chat):
        return render(p, ev)
    eid, kind, at, author, scope, origin, day = ev
    credit = (
        f"\nAdapted from Retro AI Tracker, https://retroaitracker.com/{p}-resets (CC BY 4.0)"
        if origin == "retro"
        else ""
    )
    return f"{EN_TYPES[kind]} · {NAMES[p]}\n{date(at,day).replace('МСК','MSK')}\n{scope or 'See source'}\nhttps://x.com/{author}/status/{eid}{credit}"


def command(db, p, chat, cmd, now):
    cmd = cmd.strip()
    with db:
        if cmd == "/channel" and str(chat) == os.getenv("ADMIN_ID"):
            return NAMES[p] + " · " + channel.status(db), None
        if cmd == "/delivery":
            if str(chat) != os.getenv("ADMIN_ID"):
                return "Только для администратора. / Admin only.", None
            rows = db.execute(
                "SELECT at,kind,status FROM deliveries ORDER BY rowid DESC LIMIT 10"
            ).fetchall()
            pending = db.execute("SELECT COUNT(*) FROM queue").fetchone()[0]
            lines = [f"{NAMES[p]} · В очереди / Pending · {pending}"]
            lines.extend(f"{date(t)} · {kind} · {state}" for t,kind,state in rows)
            return "\n".join(lines), None
        result = votes.handle(db, p, chat, cmd, now, extras.english(db, chat))
        if result:
            return result
        reply = extras.admin(db, chat, cmd, now)
        if reply:
            return reply, None
        if cmd in ("/en", "/ru"):
            db.execute(
                "insert or replace into prefs values(?,?)", (chat, int(cmd == "/en"))
            )
            return (
                ("English · /start to subscribe", EN_MENU)
                if cmd == "/en"
                else ("Русский · /start для подписки", MENU)
            )
        en = extras.english(db, chat)
        if cmd == "/test":
            return (
                f"🧪 {NAMES[p]} · "
                + (
                    "Private test only. No actual reset."
                    if en
                    else "Тест только для тебя. Это не реальный сброс."
                ),
                EN_MENU if en else MENU,
            )
        if cmd == "/delete":
            db.execute("delete from prefs where chat=?", (chat,))
            db.execute("delete from drafts where chat=?", (chat,))
    if en:
        if cmd.startswith("Plan · "):
            cmd = "Тариф · " + cmd[7:].replace("All", "Все")
        for k, v in EN_TYPES.items():
            if cmd in ("✅ " + v, "▫ " + v):
                cmd = cmd[:2] + TYPES[k]
    msg, kb = original(db, p, chat, cmd, now)
    if not en:
        return msg, kb
    if cmd == "/delete":
        return "Subscription deleted", []
    if msg.startswith("Для подписки"):
        return "Subscribe with /start", []
    if cmd in ("/history", "/latest"):
        return ("No events yet" if msg.startswith("Пока") else msg), EN_MENU
    if cmd == "/sources":
        return (
            "Authors and last successful checks\n@"
            + " · @".join(AUTHORS[p])
            + "\n"
            + msg.split("Успешные проверки\n")[-1]
            .replace("нет данных", "no data")
            .replace("МСК", "MSK"),
            EN_MENU,
        )
    if cmd == "/start":
        return (
            f"{NAMES[p]} alerts enabled. /vote · /results. Chat ID and preferences stored. /delete removes them. /ru switches language.",
            EN_MENU,
        )
    if cmd == "/stop":
        return "Paused", EN_MENU
    if msg.startswith("Тариф:"):

        def trans(t):
            for k, v in TYPES.items():
                t = t.replace(v, EN_TYPES[k])
            return (
                t.replace("Тариф · ", "Plan · ")
                .replace("Все", "All")
                .replace("Меню", "Menu")
            )

        return "Plan: " + msg.split(" ")[1].replace(
            "Все", "All"
        ) + " · Unknown plans included. Reports include confirmations.", [
            [trans(t) for t in r] for r in kb
        ]
    return "Menu", EN_MENU


def original(db, p, chat, cmd, now):
    cmd = cmd.strip().split("@")[0]
    with db:
        if cmd == "/delete":
            db.execute("DELETE FROM users WHERE chat=?", (chat,))
            db.execute("DELETE FROM queue WHERE chat=?", (chat,))
            return "Подписка и настройки удалены. Для возврата /start", []
        if cmd == "/start":
            db.execute(
                "INSERT OR IGNORE INTO users(chat,joined) VALUES(?,?)", (chat, now)
            )
        user = db.execute(
            "SELECT active,plan,kinds FROM users WHERE chat=?", (chat,)
        ).fetchone()
        if not user:
            return "Для подписки нажми /start", []
        active, plan, kinds = user
        if cmd in ("/stop", "🔕 Пауза"):
            db.execute("UPDATE users SET active=0 WHERE chat=?", (chat,))
            db.execute("DELETE FROM queue WHERE chat=?", (chat,))
            return "Рассылка на паузе. Удалить данные можно через /delete", MENU
        if cmd in ("/start", "🔔 Включить"):
            db.execute("UPDATE users SET active=1 WHERE chat=?", (chat,))
            return (
                f"🔔 {NAMES[p]} · подписка включена\nПришлю новые объявления о внеплановых сбросах со ссылкой на X. "
                "Личный баланс не вижу. В настройках можно выбрать тариф и события.\n"
                "/vote — сообщить о сбросе. /results — ответы. /test — проверка. /en — English. Храню ID чата и настройки. /stop — пауза, /delete — удалить данные."
            ), MENU
        if cmd in ("/history", "/latest", *MENU[0]):
            rows = db.execute(
                "SELECT * FROM events ORDER BY at DESC LIMIT ?",
                (5 if cmd in ("/history", MENU[0][1]) else 1,),
            ).fetchall()
            return (
                "\n\n".join(display(db, p, chat, row) for row in rows)
                or "Пока нет записей. Проверь /sources",
                MENU,
            )
        if cmd in ("/sources", MENU[1][1]):
            status = "\n".join(
                f'{key}: {date(get(db,key)) if get(db,key) else "нет данных"}'
                for key in ("retro", "x")
            )
            return (
                "Фильтр авторов\n@"
                + " · @".join(AUTHORS[p])
                + "\nRetro AI Tracker проверяю раз в 5 минут. X напрямую доступен с ключом."
                "\nУспешные проверки\n" + status
            ), MENU
        if cmd in ("/settings", MENU[1][0]) or cmd.startswith(
            ("Тариф · ", "✅ ", "▫ ")
        ):
            new = cmd.removeprefix("Тариф · ")
            if new in [ALL] + PLANS[p]:
                plan = new
            selected = set(kinds.split())
            for key, label in TYPES.items():
                if cmd in ("✅ " + label, "▫ " + label):
                    group = {"done", "report"} if key in ("done", "report") else {key}
                    if cmd.startswith("✅"):
                        selected.difference_update(group)
                    else:
                        selected.update(group)
            db.execute(
                "UPDATE users SET plan=?,kinds=? WHERE chat=?",
                (plan, " ".join(sorted(selected)), chat),
            )
            buttons = [
                ["Тариф · " + x for x in [ALL] + PLANS[p]][i : i + 2]
                for i in range(0, 6, 2)
            ]
            buttons += [
                [("✅ " if k in selected else "▫ ") + v]
                for k, v in TYPES.items()
                if k != "done"
            ]
            return (
                f'Тариф: {plan} · {"включено" if active else "пауза"}\n'
                "Нажми для выбора тарифа или переключения события. Сообщения и подтверждения объединены. "
                "Если тариф неизвестен, уведомление придёт всем подписанным на событие."
            ), buttons + [["Меню"]]
        return "Меню · /delete для удаления подписки", MENU


def telegram(token, method, **body):
    data = request("https://api.telegram.org/bot" + token + "/" + method, body)
    if not data["ok"]:
        raise ValueError("Telegram error")
    return data["result"]


def send(token, chat, text, menu=None):
    args = dict(chat_id=chat, text=text, link_preview_options={"is_disabled": True})
    if isinstance(menu, dict):
        args["reply_markup"] = menu
    elif menu is not None:
        args["reply_markup"] = (
            {"keyboard": menu, "resize_keyboard": True}
            if menu
            else {"remove_keyboard": True}
        )
    telegram(token, "sendMessage", **args)


def record(db, now, kind, status):
    db.execute("INSERT INTO deliveries VALUES(?,?,?)", (now, kind, status))
    db.execute("DELETE FROM deliveries WHERE rowid <= (SELECT max(rowid)-500 FROM deliveries)")


def alert(db, p, chat, ev, now):
    eid, kind, _, author, scope, origin, _ = ev
    en = extras.english(db, chat)
    parts = display(db, p, chat, ev).splitlines()
    lines = parts[:2]
    if scope and not scope.startswith(("Not stated", "Eligibility")):
        lines.append(parts[2])
    buttons = [[dict(text=f"@{author} ↗", url=f"https://x.com/{author}/status/{eid}")]]
    if origin == "retro":
        lines.append("Adapted data · CC BY 4.0" if en else "Данные адаптированы · CC BY 4.0")
        buttons[0].append(dict(text="Retro AI Tracker ↗", url=f"https://retroaitracker.com/{p}-resets"))
    current = votes.current(db, now)
    if current and kind != "saved":
        latest = db.execute(
            """SELECT id,kind FROM events WHERE day=0 AND at<=? AND kind IN ('plan','done','report')
            ORDER BY at DESC,kind='plan' ASC,id DESC LIMIT 1""", (now,)
        ).fetchone()
        if latest == (eid, kind):
            buttons.append([dict(text="Did your limit reset?" if en else "У тебя сбросился лимит?",
                                 callback_data=f"/vote {current[0]}")])
    return "\n".join(lines), {"inline_keyboard": buttons}


def deliver(db, p, token, now, sender=send):
    rows = db.execute(
        """SELECT q.chat,q.id,q.kind,e.at,e.author,e.scope,e.origin,e.day,u.active,u.plan,u.kinds FROM queue q
        LEFT JOIN events e USING(id,kind) JOIN users u USING(chat)
        WHERE due<=? ORDER BY e.at LIMIT 20""",
        (now,),
    ).fetchall()
    for chat, *rest in rows:
        ev = rest[:7]
        active, plan, kinds = rest[7:]
        key = (chat, ev[0], ev[1])
        status = "skipped"
        try:
            if ev[1] in ("clock", "manual"):
                note = db.execute(
                    "select ru,en from notes where id=? and expires>?", (ev[0], now)
                ).fetchone()
                if active and note and (ev[1] == "manual" or "plan" in kinds.split()):
                    sender(token, chat, note[int(extras.english(db, chat))])
                    status = "sent"
                    time.sleep(0.06)
            elif (
                active
                and ev[1] in kinds.split()
                and matches(p, plan, ev[4])
                and ev[2] >= now - 86400
            ):
                message, menu = alert(db, p, chat, ev, now)
                sender(token, chat, message, menu)
                status = "sent"
                time.sleep(0.06)
        except (OSError, ValueError, EOFError) as exc:
            code = getattr(exc, "code", None)
            reason = f"HTTP {code}" if code else type(exc).__name__
            if code in (400, 403):
                status = "failed " + reason
                if code == 403:
                    command(db, p, chat, "/stop", now)
            else:
                delay = 60
                if code == 429:
                    try:
                        delay = max(1, int(json.load(exc.fp)["parameters"]["retry_after"]) + 1)
                    except Exception:
                        pass
                with db:
                    record(db, now, ev[1], "retry " + reason)
                    db.execute(
                        "UPDATE queue SET due=? WHERE chat=? AND id=? AND kind=?",
                        (now + delay, *key),
                    )
                if code == 429:
                    time.sleep(delay)
                    return
                continue
        with db:
            record(db, now, ev[1], status)
            db.execute("DELETE FROM queue WHERE chat=? AND id=? AND kind=?", key)


def worker(path, p, token, role):
    db = database(path)
    pause = 2
    while True:
        try:
            now = int(time.time())
            if role in ("retro", "x"):
                interval = 180 if role == "retro" else 120
                if now - get(db, role) < interval:
                    time.sleep(2)
                    continue
                items = []
                events = (
                    tracker(p)
                    if role == "retro"
                    else direct(
                        p,
                        token,
                        max(now - 86400, (get(db, role) or now) - 600),
                        items=items,
                    )
                )
                ingest(db, p, events, now, role)
                if items:
                    extras.schedule(db, p, items, now, date, matches)
                logging.info("%s %s OK (%s)", p, role, len(events))
            elif role == "channel":
                channel.deliver(db, p, token, now, send, render)
                time.sleep(3)
            elif role == "queue":
                deliver(db, p, token, now)
                time.sleep(1)
            else:
                updates = telegram(
                    token,
                    "getUpdates",
                    offset=get(db, "offset"),
                    timeout=15,
                    allowed_updates=["message", "callback_query"],
                )
                for update in updates:
                    cb = update.get("callback_query")
                    msg = update.get("message", {})
                    if cb:
                        origin = cb.get("message", {}).get("chat", {})
                        if (
                            origin.get("type") == "private"
                            and origin["id"] == cb["from"]["id"]
                            and cb.get("data", "").startswith(("/vote ", "/review "))
                        ):
                            msg = {"chat": origin, "text": cb["data"]}
                        try:
                            telegram(
                                token, "answerCallbackQuery", callback_query_id=cb["id"]
                            )
                        except HTTPError:
                            pass
                    if msg.get("chat", {}).get("type") == "private" and "text" in msg:
                        chat = msg["chat"]["id"]
                        reply, menu = command(
                            db, p, chat, msg["text"], int(time.time())
                        )
                        try:
                            send(token, chat, reply, menu)
                        except HTTPError as exc:
                            if exc.code != 403:
                                raise
                            command(db, p, chat, "/delete", now)
                    with db:
                        put(db, "offset", update["update_id"] + 1)
            pause = 2
        except Exception as exc:
            logging.warning(
                "%s %s %s %s", p, role, type(exc).__name__, getattr(exc, "code", "")
            )
            time.sleep(max(pause, 305 if role in ("retro", "x") else 0))
            pause = min(pause * 2, 900)


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())
    tokens = {p: os.getenv(p.upper() + "_BOT_TOKEN") for p in AUTHORS}
    if not any(tokens.values()) or tokens["codex"] == tokens["claude"]:
        raise SystemExit(
            "Нужен хотя бы один Telegram-токен. Для двух ботов токены должны различаться."
        )
    Path("data").mkdir(exist_ok=True)
    for p, token in tokens.items():
        if not token:
            continue
        if not re.fullmatch(r"\d+:[\w-]{25,}", token):
            raise SystemExit("Проверь формат токена " + p)
        path = f"data/{p}.sqlite"
        database(path).close()
        roles = {"retro": None, "queue": token, "telegram": token}
        if channel.target() and tokens["codex"]:
            roles["channel"] = tokens["codex"]
        if os.getenv("X_BEARER_TOKEN"):
            roles["x"] = os.environ["X_BEARER_TOKEN"]
        for role, secret in roles.items():
            Thread(target=worker, args=(path, p, secret, role), daemon=True).start()
    if os.getenv("PUBLISH_VOTES") == "1":
        import publish_votes

        paths = {p: f"data/{p}.sqlite" for p, t in tokens.items() if t}
        Thread(target=publish_votes.run, args=(paths,), daemon=True).start()
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
