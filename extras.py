import os, re, time, secrets
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS prefs(chat INTEGER PRIMARY KEY, en INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY,ru TEXT,en TEXT,expires INTEGER,root TEXT);
CREATE TABLE IF NOT EXISTS drafts(chat INTEGER PRIMARY KEY,code TEXT,body TEXT,expires INTEGER);
"""


def english(db, chat):
    row = db.execute("select en from prefs where chat=?", (chat,)).fetchone()
    return bool(row and row[0])


def deadline(text, at):
    s = re.sub(r"^(@\w+\s+)+", "", text.strip().lower())
    if "?" in s or re.search(
        r"\b(not|maybe|might|no|before|by|yesterday|probably)\b|n't", s
    ):
        return
    matches = list(
        re.finditer(
            r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\s+(pst|pdt|pt|utc|gmt)\b", s
        )
    )
    if len(matches) != 1:
        return
    m = matches[0]
    zone = (
        ZoneInfo("America/Los_Angeles")
        if m[4] == "pt"
        else timezone(timedelta(hours={"pst": -8, "pdt": -7, "utc": 0, "gmt": 0}[m[4]]))
    )
    local = datetime.fromtimestamp(at, zone)
    dt = local.replace(
        hour=int(m[1]) % 12 + 12 * (m[3] == "pm"),
        minute=int(m[2] or 0),
        second=0,
        microsecond=0,
    )
    if "tomorrow" in s:
        dt += timedelta(days=1)
    if dt.timestamp() > at and (dt.timestamp() - at) <= 172800:
        return int(dt.timestamp())


def schedule(db, p, items, now, date, matches):
    with db:
        for post, author in sorted(items, key=lambda row: row[0]["created_at"]):
            from sources import stamp

            at = stamp(post["created_at"])
            root = post.get("conversation_id", post["id"])
            row = db.execute(
                "select scope,at from events where id=? and kind='plan' and lower(author)=lower(?)",
                (root, author),
            ).fetchone()
            if not row or at < row[1] or at - row[1] > 86400:
                continue
            if post["id"] != root and not any(
                r["type"] == "replied_to" for r in post.get("referenced_tweets", [])
            ):
                continue
            when = deadline(post["text"], at)
            if not when or when <= now:
                continue
            if (
                post["id"] != root
                and not re.fullmatch(
                    r"(@\w+\s+)*(?:at |around )?\d{1,2}(?::\d\d)?\s*(?:am|pm)\s+(?:pst|pdt|pt|utc|gmt)[.! ]*",
                    post["text"].strip(),
                    re.I,
                )
                and "reset" not in post["text"].lower()
            ):
                continue
            key = "time-" + root + "-" + str(when)
            if db.execute("select 1 from notes where id=?", (key,)).fetchone():
                continue
            db.execute(
                "delete from queue where id in (select id from notes where root=?)",
                (root,),
            )
            link = f'https://x.com/{author}/status/{post["id"]}'
            for minutes in (0, 30, 5):
                due = when - minutes * 60 if minutes else now
                if due < now:
                    continue
                prefix = f"⏰ За {minutes} мин. · " if minutes else "🗓 "
                eng = f"⏰ {minutes} min · " if minutes else "🗓 "
                ru = f"{prefix}Ожидаемый сброс · {date(when)}\n{link}"
                en = f'{eng}Expected reset · {date(when).replace("МСК","MSK")}\n{link}'
                nid = key if not minutes else key + "-" + str(minutes)
                db.execute(
                    "INSERT INTO notes VALUES(?,?,?,?,?)",
                    (nid, ru, en, min(when, due + 180) if minutes else when, root),
                )
                for chat, plan in db.execute(
                    "select chat,plan from users where active and kinds like '%plan%'"
                ):
                    if matches(p, plan, row[0]):
                        db.execute(
                            "insert or ignore into queue values(?,?,'clock',?)",
                            (chat, nid, due),
                        )


def admin(db, chat, text, now):
    if text == "/id":
        return str(chat)
    if str(chat) != os.getenv("ADMIN_ID"):
        return
    if text == "/admin":
        total, active = db.execute("select count(*),sum(active) from users").fetchone()
        return f"Всего {total} · активны {active or 0}\n/review — отметить сброс\n/announce текст — предпросмотр\n/cancel — отмена"
    if text == "/cancel":
        db.execute("delete from drafts where chat=?", (chat,))
        return "Отменено"
    if text.startswith("/announce "):
        body = text[10:].strip()
        if not 1 <= len(body) <= 1500:
            return "Допустимо 1–1500 символов"
        code = secrets.token_hex(4)
        db.execute(
            "insert or replace into drafts values(?,?,?,?)",
            (chat, code, body, now + 300),
        )
        return f"Черновик для всех активных подписчиков этого бота\n{body}\n\nОтправить в течение 5 минут\n/confirm {code}"
    if text.startswith("/confirm "):
        code = text[9:].strip()
        row = db.execute(
            "select body from drafts where chat=? and code=? and expires>?",
            (chat, code, now),
        ).fetchone()
        if not row:
            return "Нет действующего черновика"
        db.execute("delete from drafts where chat=?", (chat,))
        db.execute(
            "insert into notes values(?,?,?,?,NULL)",
            (code, "📢 Администратор\n" + row[0], "📢 Admin\n" + row[0], now + 86400),
        )
        db.execute(
            "insert into queue select chat,?,'manual',? from users where active",
            (code, now),
        )
        return "Добавлено в очередь"
