"""Run from the ResetAlert project directory. No network access."""

import os
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing


def backup(root):
    data = root / "data"
    files = [data / (p + ".sqlite") for p in ("codex", "claude")]
    if not all(p.is_file() for p in files):
        raise SystemExit("Открой папку ResetAlert с обеими базами в data/.")
    folder = Path(tempfile.mkdtemp(prefix="backup-", dir=data))
    for src in files:
        with closing(
            sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            with closing(sqlite3.connect(folder / src.name)) as copy:
                db.backup(copy)
                if copy.execute("pragma integrity_check").fetchall() != [("ok",)]:
                    raise SystemExit("Ошибка проверки копии " + src.name)
                for table in ("users", "prefs", "votes", "events", "channel_posts"):
                    copy.execute("select 1 from " + table + " limit 1")
                print(src.name, "OK")
    return folder


if __name__ == "__main__":
    os.umask(0o077)
    print("Локальная копия", backup(Path.cwd()))
