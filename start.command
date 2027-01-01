#!/bin/bash
set -e
cd "$(dirname "$0")"
umask 077
python3 -c 'import sys; assert sys.version_info >= (3,10), "Нужен Python 3.10+"'
python3 setup_mac.py
echo 'Открой каждого бота в Telegram. Отправь /start и /test. Для остановки нажми Ctrl+C.'
exec python3 bot.py
