from bot import telegram
import getpass, os, re, sys, pathlib


def setup():
    os.umask(0o077)
    target = pathlib.Path(".env")
    if target.exists():
        return
    values = []
    for var, label in [
        ("CODEX_BOT_TOKEN", "ChatGPT / Codex"),
        ("CLAUDE_BOT_TOKEN", "Claude"),
    ]:
        while True:
            token = getpass.getpass(
                label + " · вставь токен или Enter для пропуска: "
            ).strip()
            if not token:
                break
            if not re.fullmatch(r"\d+:[\w-]{25,}", token) or token in values:
                print("Проверь формат и убедись, что токены разные.")
                continue
            try:
                me = telegram(token, "getMe")
                hook = telegram(token, "getWebhookInfo")
            except Exception as e:
                print(
                    "Не удалось проверить токен. Проверь интернет и токен.",
                    getattr(e, "code", ""),
                )
                continue
            if hook["url"]:
                sys.exit("У бота уже настроен webhook. Настройки не изменены.")
            print(label + " → @" + me["username"])
            if input("Это нужный бот? [да/нет] ").strip().lower() in (
                "да",
                "д",
                "y",
                "yes",
            ):
                break
        values.append(token)
    if not any(values):
        sys.exit("Токены не введены")
    with target.open("x") as out:
        out.write(
            f"CODEX_BOT_TOKEN={values[0]}\nCLAUDE_BOT_TOKEN={values[1]}\nX_BEARER_TOKEN=\nADMIN_ID=\n"
        )


if __name__ == "__main__":
    setup()
