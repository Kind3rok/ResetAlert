"""Opt-in aggregate export. Never stages files in the application repository."""

import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

from votes import summary

BRANCH = "resetalert-data"
REMOTE = "https://github.com/Kind3rok/ResetAlert.git"


def publish(data, remote=REMOTE):
    with tempfile.TemporaryDirectory() as tmp:

        def git(*args):
            return subprocess.run(
                ["git", *args],
                cwd=tmp,
                check=True,
                timeout=45,
                env={
                    **{
                        k: v
                        for k, v in os.environ.items()
                        if k
                        not in (
                            "CODEX_BOT_TOKEN",
                            "CLAUDE_BOT_TOKEN",
                            "X_BEARER_TOKEN",
                            "ADMIN_ID",
                        )
                    },
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_AUTHOR_NAME": "ResetAlert",
                    "GIT_COMMITTER_NAME": "ResetAlert",
                    "GIT_AUTHOR_EMAIL": "resetalert@users.noreply.github.com",
                    "GIT_COMMITTER_EMAIL": "resetalert@users.noreply.github.com",
                },
                capture_output=True,
                text=True,
            ).stdout.strip()

        git("init", "-q")
        if git("ls-remote", "--heads", remote, "refs/heads/" + BRANCH):
            git("fetch", "-q", "--depth=1", remote, "refs/heads/" + BRANCH)
            git("checkout", "-q", "--detach", "FETCH_HEAD")
            if git("ls-files") != "votes.json" or Path(tmp, "votes.json").is_symlink():
                raise ValueError("Unexpected branch contents")
            if json.loads(Path(tmp, "votes.json").read_text()).get("polls") == data:
                return
        payload = {"published": int(time.time()), "polls": data}
        Path(tmp, "votes.json").write_text(json.dumps(payload, sort_keys=True) + "\n")
        git("add", "--", "votes.json")
        git("commit", "-qm", "data: refresh anonymous poll totals")
        git("push", "-q", remote, "HEAD:refs/heads/" + BRANCH)


def run(paths):
    previous = None
    while True:
        try:
            now = int(time.time())
            data = {}
            for provider, path in paths.items():
                with sqlite3.connect(path, timeout=10) as db:
                    data[provider] = summary(db, provider, now)
                db.close()
            if data != previous:
                publish(data)
                previous = data
                logging.info("Poll totals synced to %s", BRANCH)
        except Exception as exc:
            logging.warning(
                "Cannot sync poll totals (%s). Check GitHub access. Retrying in 2 minutes.",
                type(exc).__name__,
            )
        time.sleep(120)
