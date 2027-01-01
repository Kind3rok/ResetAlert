"""One private Telegram account, one mutable response per announcement."""

import os
import re
from datetime import datetime, timezone, timedelta
from sources import PLANS

WINDOW = 48 * 3600
AFTER = 12 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS votes(
    event TEXT,chat INTEGER,plan TEXT,answer INTEGER CHECK(answer IN (0,1)),
    PRIMARY KEY(event,chat));
CREATE TABLE IF NOT EXISTS reviews(event TEXT PRIMARY KEY, approved INTEGER);
"""


def current(db, now):
    rows = db.execute(
        """SELECT id,at,author,kind FROM events
        WHERE kind IN ('plan','done','report') AND day=0 AND at BETWEEN ? AND ?
        ORDER BY at DESC,kind='plan' ASC,id DESC LIMIT 2""",
        (now - WINDOW - AFTER, now),
    ).fetchall()
    if not rows:
        return None
    row = rows[0]
    if row[3] == "plan":
        if now - row[1] >= WINDOW:
            return None
    else:
        if now - row[1] >= AFTER:
            return None
        # Keep votes only for the immediately preceding, still-open announcement.
        if len(rows) == 2 and rows[1][3] == "plan" and row[1] - rows[1][1] < WINDOW:
            row = rows[1]
    return row if re.fullmatch(r"[0-9]{1,22}", row[0]) else None


def summary(db, p, now):
    row = current(db, now)
    if not row:
        return None
    event = row[0]
    by = {}
    for plan, yes, no in db.execute(
        "SELECT plan,sum(answer),count(*)-sum(answer) FROM votes WHERE event=? GROUP BY plan",
        (event,),
    ):
        if plan in PLANS[p] + ["Other"]:
            by[plan] = [yes, no]
    approved = db.execute(
        "SELECT approved FROM reviews WHERE event=?", (event,)
    ).fetchone()
    return dict(event=event, plans=by, admin=bool(approved and approved[0]))


def handle(db, p, chat, cmd, now, en):
    def tr(a, b):
        return b if en else a

    if cmd == "/delete":
        db.execute("DELETE FROM votes WHERE chat=?", (chat,))
        return
    if cmd.startswith("/start vote_"):
        cmd = "/vote " + cmd[12:].replace("_", " ")
    if cmd.split(" ")[0] not in ("/vote", "/review", "/results", "/unvote"):
        return
    if cmd == "/unvote":
        db.execute("DELETE FROM votes WHERE chat=?", (chat,))
        return tr("Твои ответы удалены.", "Your votes have been deleted."), None
    owner = str(chat) == os.getenv("ADMIN_ID")
    if cmd.startswith("/review") and not owner:
        return tr("Только для администратора.", "Admin only."), None
    row = current(db, now)
    if not row:
        return tr("Сейчас нет открытых опросов.", "No active polls."), None
    eid, at, author, _ = row
    link = f"https://x.com/{author}/status/{eid}"
    stamp = datetime.fromtimestamp(at, timezone(timedelta(hours=3))).strftime(
        "%d.%m %H:%M"
    )
    parts = cmd.split()
    if len(parts) > 1 and parts[1] != eid:
        return (
            tr(
                "Опрос завершён. Текущий опрос — /vote",
                "Poll closed. Current poll — /vote",
            ),
            None,
        )

    def button(title, code):
        return dict(text=title, callback_data=code)

    intro = tr("Публикация", "Post") + f" · {stamp} MSK\n{link}\n"
    if parts[0] == "/review":
        if len(parts) == 1:
            return intro + tr(
                "Отметка администратора видна на сайте отдельно от источника.",
                "Admin status is separate from the source.",
            ), {
                "inline_keyboard": [
                    [
                        button(
                            "✅ " + tr("Подтвердить", "Confirm"), f"/review {eid} yes"
                        ),
                        button(tr("Снять отметку", "Revoke"), f"/review {eid} no"),
                    ]
                ]
            }
        if len(parts) != 3 or parts[-1] not in ("yes", "no"):
            return " /review", None
        db.execute(
            "INSERT OR REPLACE INTO reviews VALUES(?,?)", (eid, int(parts[-1] == "yes"))
        )
        return (
            tr("Отметка администратора сохранена. ", "Admin status saved. ")
            + "/results",
            None,
        )
    prefix = ""
    if parts[0] == "/vote":
        if len(parts) <= 2:
            return intro + tr(
                "У тебя обновился лимит? В открытый доступ попадут только суммарные результаты по тарифам. Ответ можно изменить или удалить через /unvote.",
                "Did your limit reset? Only plan totals are public. Change your answer or delete with /unvote.",
            ), {
                "inline_keyboard": [
                    [
                        button(tr("✅ Сбросился", "✅ Reset"), f"/vote {eid} yes"),
                        button(tr("⏳ Пока нет", "⏳ Not yet"), f"/vote {eid} no"),
                    ]
                ]
            }
        if len(parts) not in (3, 4) or parts[2] not in ("yes", "no"):
            return "/vote", None
        plans = PLANS[p] + ["Other"]
        if len(parts) == 3:
            buttons = [
                button(x if x != "Other" else tr("Другой", "Other"), cmd + " " + x)
                for x in plans
            ]
            return intro + (
                tr("Сбросился", "Reset")
                if parts[2] == "yes"
                else tr("Пока нет", "Not yet")
            ) + tr(
                "\nВыбери тариф. В GitHub сохраняются общие итоги по тарифам. Удалить свой ответ из текущей сводки — /unvote.",
                "\nSelect a plan. Totals by plan are public on GitHub. Remove your vote from current totals with /unvote.",
            ), {
                "inline_keyboard": [
                    buttons[j : j + 2] for j in range(0, len(buttons), 2)
                ]
            }
        if parts[-1] not in plans:
            return "/vote", None
        db.execute(
            "INSERT OR REPLACE INTO votes VALUES(?,?,?,?)",
            (eid, chat, parts[-1], int(parts[2] == "yes")),
        )
        prefix = tr("Ответ учтён. Изменить — /vote\n", "Vote saved. Change — /vote\n")
    data = summary(db, p, now)
    yes = sum(pair[0] for pair in data["plans"].values())
    no = sum(pair[1] for pair in data["plans"].values())
    rows = [
        prefix + intro,
        tr("Пользователи · сбросился / пока нет", "Users · reset / not yet"),
        f"{yes} / {no}",
    ]
    rows.extend(f"{name} · {a} / {b}" for name, (a, b) in data["plans"].items())
    if data["admin"]:
        rows.append(tr("Подтверждено администратором", "Confirmed by admin"))
    rows.append(tr("Ожидаем подтверждения источника.", "Awaiting source confirmation."))
    return "\n".join(rows), None
