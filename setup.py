"""Локальная настройка, секреты вводятся без отображения в терминале."""
import getpass, json, os, urllib.request, urllib.parse
from pathlib import Path
root=Path(__file__).resolve().parent
path=root/'.env'
if path.exists():
    raise SystemExit('.env уже существует. Измените его вручную, чтобы не потерять настройки.')
config=json.loads((root/'config.example.json').read_text(encoding='utf-8'))
print('Введите ключи: они не отображаются на экране и сохраняются только на этом компьютере.')
for key,label in [('telegram_token','Токен Telegram-бота'),('tgstat_token','Токен TGStat Search API'),('apinex_api_key','Ключ APInex')]:
    value=getpass.getpass(label+': ').strip()
    if not value: raise SystemExit('Пустой ключ. Настройка отменена.')
    config[key]=value
print('Напишите вашему боту /start в личном чате, затем нажмите Enter.')
input()
try:
    url='https://api.telegram.org/bot'+config['telegram_token']+'/getUpdates'
    with urllib.request.urlopen(url,timeout=20) as response: data=json.load(response)
    ids={str(u['message']['chat']['id']) for u in data.get('result',[]) if 'message' in u and u['message'].get('chat',{}).get('type')=='private'}
    if len(ids)==1:
        print('Найден числовой ID личного чата:',next(iter(ids)))
        answer=input('Это ваш чат? [y/N]: ').strip().lower()
        if answer in ('y','yes','д','да'): config['owner_id']=next(iter(ids))
except Exception:
    print('Не удалось получить ID автоматически.')
if str(config['owner_id']).startswith('ВСТАВЬТЕ'):
    config['owner_id']=input('Введите числовой ID вашего личного чата: ').strip()
if not config['owner_id'].isdigit(): raise SystemExit('ID должен состоять из цифр. Настройка отменена.')
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w',encoding='utf-8') as f:
    for key in ('telegram_token','owner_id','tgstat_token','apinex_api_key'):
        f.write(key.upper()+'='+str(config[key])+'\n')
    f.write('VOICE_ENABLED=false\n')
print('Готово. Запустите python3 bot.py')
