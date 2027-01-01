#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
git rev-parse --show-toplevel >/dev/null
python3 - <<'PY'
from pathlib import Path
import os
p=Path('.env')
if not p.exists(): raise SystemExit('Сначала выполни bash start.command для настройки ботов.')
print('В отдельную публичную ветку Kind3rok/ResetAlert (resetalert-data) раз в две минуты при изменениях будут отправляться только сводные числа по тарифам, отметка администратора, ID анонса и время. В истории Git сохранятся прошлые сводки.')
with open('/dev/tty','r') as term:
    print('Включить публикацию? [да/нет]',flush=True)
    if term.readline().strip().lower() not in ('да','yes','y'): raise SystemExit('Настройки не изменены.')
    print('Твой числовой Telegram ID из /id (Enter — оставить прежнюю настройку):',flush=True)
    uid=term.readline().strip()
if uid and not(uid.isascii() and uid.isdigit() and int(uid)>0):raise SystemExit('Нужен числовой Telegram ID.')
updates={'PUBLISH_VOTES':'1'}
if uid:updates['ADMIN_ID']=uid
lines=[s for s in p.read_text().splitlines() if s.split('=',1)[0].strip() not in updates]
temp=Path('.env.votes.tmp')
with temp.open('x') as out:
    out.write('\n'.join(lines+[k+'='+v for k,v in updates.items()])+'\n')
os.replace(temp,p)
PY
exec bash start.command
