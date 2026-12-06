import json, os, time, sqlite3, urllib.request, urllib.parse, urllib.error, sys, re
import agents
import portfolio
import estimate_widget
import knowledge
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# config.json from earlier versions remains supported. Local .env takes priority.
config_file = ROOT / 'config.json'
cfg = json.loads(config_file.read_text(encoding='utf-8')) if config_file.exists() else json.loads((ROOT / 'config.example.json').read_text(encoding='utf-8'))
env_path = ROOT / '.env'
if env_path.exists():
    for line in env_path.read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            if key in ('TELEGRAM_TOKEN', 'OWNER_ID', 'TGSTAT_TOKEN', 'APINEX_API_KEY', 'VOICE_ENABLED', 'PORTFOLIO_CHANNEL'):
                cfg[key.lower()] = value.strip()
for key in ('TELEGRAM_TOKEN', 'OWNER_ID', 'TGSTAT_TOKEN', 'APINEX_API_KEY', 'VOICE_ENABLED', 'PORTFOLIO_CHANNEL'):
    if key in os.environ: cfg[key.lower()] = os.environ[key]
for key in ('telegram_token', 'owner_id', 'tgstat_token', 'apinex_api_key'):
    if not cfg.get(key) or str(cfg[key]).startswith('ВСТАВЬТЕ'):
        sys.exit('Заполните настройку ' + key + ' в config.json')
if not str(cfg.get('apinex_model', 'free/deepseek-v4-flash-0731')).startswith('free/'):
    sys.exit('Разрешены только модели APInex с префиксом free/.')
if not str(cfg['owner_id']).isdigit():
    sys.exit('owner_id должен быть числовым ID вашего личного чата.')
DB = sqlite3.connect(ROOT / 'jobs.sqlite3')
DB.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, text TEXT, link TEXT, sent INTEGER DEFAULT 0)')
if 'retry_after' not in {row[1] for row in DB.execute('PRAGMA table_info(jobs)')}:
    DB.execute('ALTER TABLE jobs ADD COLUMN retry_after INTEGER NOT NULL DEFAULT 0')
DB.execute('CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT)')
DB.execute('CREATE TABLE IF NOT EXISTS job_screenings (job_id TEXT PRIMARY KEY, relevant INTEGER NOT NULL, summary TEXT NOT NULL)')
DB.commit()
portfolio.init(DB)
knowledge.init(DB)

def request(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=40) as response:
        return json.load(response)

def telegram(method, params):
    result = request('https://api.telegram.org/bot' + cfg['telegram_token'] + '/' + method, urllib.parse.urlencode(params).encode())
    if not result.get('ok'): raise RuntimeError('Telegram: ' + str(result.get('description')))
    return result['result']

def send(message, chat=None):
    for i in range(0, len(message), 3800):
        telegram('sendMessage', {'chat_id': chat or cfg['owner_id'], 'text': message[i:i+3800], 'disable_web_page_preview': 'true'})

def complete(messages, max_tokens):
    payload = {'model': cfg.get('apinex_model', 'free/deepseek-v4-flash-0731'),
               'messages': messages, 'max_tokens': max_tokens, 'temperature': 0.2}
    result = request('https://api.apinex.bond/v1/chat/completions',
                     json.dumps(payload, ensure_ascii=False).encode(),
                     {'Authorization': 'Bearer ' + cfg['apinex_api_key'], 'Content-Type': 'application/json'})
    try:
        answer = result['choices'][0]['message']['content']
    except (TypeError, KeyError, IndexError) as exc:
        raise ValueError('APInex не вернул ответ. Попробуйте ещё раз.') from exc
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError('APInex вернул пустой ответ. Попробуйте ещё раз.')
    return answer.strip()


team = agents.Team(complete, DB, ROOT / 'prices.txt')


def screen_job(ident, text):
    row = DB.execute('SELECT relevant, summary FROM job_screenings WHERE job_id=?', (ident,)).fetchone()
    if row:
        return {'relevant': bool(row[0]), 'summary': row[1]}
    result = team.screen(text)
    with DB:
        DB.execute('INSERT OR REPLACE INTO job_screenings VALUES (?,?,?)',
                   (ident, result['relevant'], result['summary']))
    return result


def estimate_text(result):
    return result['scope'] + '\n\nОценка: ' + result['estimate'] + '\n\nУточнить: ' + result['questions']


def prepare_reply(job):
    estimate = team.estimate(job)
    reply, offer = team.draft_reply(job, estimate)
    return estimate_text(estimate) + '\n\nОтклик:\n' + reply + '\n\nПредложение:\n' + offer


def analyze(job_id, chat):
    row = DB.execute('SELECT text, link FROM jobs WHERE id=?', (job_id,)).fetchone()
    if not row:
        send('Вакансия не найдена.', chat)
        return
    send('Разбираю вакансию…', chat)
    result = screen_job(job_id, row[0])
    if not result['relevant']:
        send('Возможно, не подходит. ' + result['summary'] + '\nИсточник: ' + row[1], chat)
        return
    answer = result['summary'] + '\n\n' + prepare_reply(row[0]) + '\n\nИсточник: ' + row[1]
    send(answer, chat)
    knowledge.remember(DB, 'Вакансия ' + job_id + ': ' + row[0], answer)


def price_card(chat, reference, *, text_only=False):
    if not reference:
        send('Укажите услугу, например /price вебинар или /price домен Tilda.', chat)
        return
    query = reference
    if reference.isdecimal():
        row = DB.execute('SELECT text FROM jobs WHERE id=?', (reference,)).fetchone()
        if not row:
            send('Вакансия не найдена. Можно искать по названию услуги.', chat)
            return
        query = row[0]
    rates = estimate_widget.find_rates(ROOT / 'prices.txt', query)
    estimate_widget.deliver(chat, rates, reference, telegram, send, text_only=text_only)


def job_action(call):
    chat = call.get('message', {}).get('chat', {})
    if (chat.get('type') != 'private' or str(chat.get('id')) != str(cfg['owner_id'])
            or str(call['from']['id']) != str(cfg['owner_id'])):
        return
    match = re.fullmatch(r'job:(price|analyze):([0-9]{1,24})', call.get('data', ''))
    if not match:
        return
    telegram('answerCallbackQuery', {'callback_query_id': call['id']})
    action, ident = match.groups()
    if action == 'price':
        price_card(chat['id'], ident)
    else:
        analyze(ident, chat['id'])


def notify_job(ident, summary, text, link):
    buttons = [[{'text': 'Подготовить отклик', 'callback_data': 'job:analyze:'+ident},
                {'text': 'Оценить по прайсу', 'callback_data': 'job:price:'+ident}]]
    telegram('sendMessage', {
        'chat_id': cfg['owner_id'], 'disable_web_page_preview': 'true',
        'text': '🔎 Возможная заявка\n\n'+str(summary)[:450]+'\n\n'+text[:2200]+'\n\n'+link,
        'reply_markup': json.dumps({'inline_keyboard': buttons}, ensure_ascii=False),
    })


def portfolio_draft(material, media_kind='текст'):
    return team.caption(material, media_kind)


def chat_assistant(text):
    # Explicit commands and Russian phrases work the same way after transcription.
    route = re.match(r'^(/estimate|оцени|/reply|(?:напиши|подготовь|составь) отклик|'
                     r'подготовь подпись)(?=$|[\s:,])', text, flags=re.I)
    if route:
        task = text[route.end():].lstrip(' :,\n')
        if not task:
            return 'Добавьте описание задачи или текст объявления.'
        intent = route[1].lower()
        if intent in ('/estimate', 'оцени'):
            answer = estimate_text(team.estimate(task))
        elif intent == 'подготовь подпись':
            answer = portfolio_draft(task)
        else:
            answer = prepare_reply(task)
    else:
        answer = team.chat(text)
    knowledge.remember(DB, text, answer)
    return answer


def transcribe(voice):
    if str(cfg.get('voice_enabled','false')).lower() not in ('1','true','yes'):
        raise ValueError('Голос отключён: установите VOICE_ENABLED=true в .env после проверки стоимости APInex STT.')
    if voice.get('duration',0)>180 or voice.get('file_size',0)>5_000_000:
        raise ValueError('Голосовое слишком длинное: максимум 3 минуты и 5 МБ.')
    info=telegram('getFile',{'file_id':voice['file_id']})
    path=info['file_path']
    if not path.startswith('voice/') or '..' in path: raise ValueError('Неподдерживаемый тип файла Telegram.')
    url='https://api.telegram.org/file/bot'+cfg['telegram_token']+'/'+path
    with urllib.request.urlopen(url,timeout=40) as response:
        audio=response.read(5_000_001)
    if len(audio)>5_000_000 or not audio.startswith(b'OggS'): raise ValueError('Ожидается голосовое OGG до 5 МБ.')
    result=request('https://api.apinex.bond/v1/tools/voice/stt?language=ru',audio,{'Authorization':'Bearer '+cfg['apinex_api_key'],'Content-Type':'audio/ogg'})
    text=result['results']['channels'][0]['alternatives'][0]['transcript'].strip()
    if not text: raise ValueError('Речь не распознана. Попробуйте ещё раз.')
    return text

def get_updates():
    row=DB.execute("SELECT value FROM state WHERE key='offset'").fetchone()
    updates=telegram('getUpdates',{'offset':int(row[0]) if row else 0,'timeout':1,'allowed_updates':'["message","callback_query"]'})
    for update in updates:
        if update.get('callback_query'):
            try:
                call = update['callback_query']
                if call.get('data', '').startswith('job:'):
                    job_action(call)
                else:
                    portfolio.callback(sys.modules[__name__], call)
            except Exception as e:
                print('Ошибка кнопки:',type(e).__name__,flush=True)
                send('Не удалось выполнить действие. Попробуйте ещё раз.')
            DB.execute("INSERT OR REPLACE INTO state VALUES ('offset',?)",(str(update['update_id']+1),)); DB.commit()
            continue
        msg=update.get('message',{}); chat=msg.get('chat',{}).get('id'); text=msg.get('text','').strip()
        if str(chat)==str(cfg['owner_id']):
            try:
                command, *args = text.split(maxsplit=1) or ['']
                if command in ('/price', '/price_text'):
                    price_card(chat, args[0] if args else '', text_only=command == '/price_text')
                elif command == '/agents':
                    send(agents.GUIDE, chat)
                elif command in ('/estimate', '/reply'):
                    send(chat_assistant(text), chat)
                elif text and portfolio.edit_pending(sys.modules[__name__],text):
                    pass
                elif msg.get('voice'):
                    if str(cfg.get('voice_enabled','false')).lower() not in ('1','true','yes'):
                        send('Голос отключён. Проверьте стоимость APInex STT и установите VOICE_ENABLED=true в .env.',chat)
                    else:
                        transcript=transcribe(msg['voice'])
                        send('Распознал: '+transcript,chat)
                        send(chat_assistant(transcript),chat)
                elif text.startswith('/portfolio'):
                    details=text[len('/portfolio'):].strip()
                    send('Черновик поста для портфолио (проверьте факты перед публикацией):\n\n'+portfolio_draft(details),chat)
                elif portfolio.identify(msg):
                    portfolio.create(sys.modules[__name__],msg)
                elif text.startswith('/case '):
                    body=text[len('/case '):].strip()
                    parts=body.split(' | ',1)
                    case_id=knowledge.add_case(DB,parts[0],parts[1] if len(parts)>1 else '')
                    send('Кейс №'+str(case_id)+' сохранён как подтверждённый и может использоваться в откликах.',chat)
                elif text == '/cases':
                    rows=DB.execute('SELECT id,facts,link FROM cases WHERE active=1 ORDER BY id DESC LIMIT 30').fetchall()
                    send('Подтверждённые кейсы:\n'+'\n\n'.join('№'+str(i)+' '+facts+(' | '+link if link else '') for i,facts,link in rows) if rows else 'Подтверждённых кейсов пока нет. Добавьте: /case описание | ссылка',chat)
                elif text.startswith('/forgetcase '):
                    ident=text.split(maxsplit=1)[1].strip()
                    if not ident.isdigit(): raise ValueError('Укажите номер кейса: /forgetcase 1')
                    cur=DB.execute('UPDATE cases SET active=0 WHERE id=? AND active=1',(int(ident),)); DB.commit()
                    send('Кейс исключён из поиска.' if cur.rowcount else 'Кейс не найден.',chat)
                elif text=='/clear':
                    DB.execute('DELETE FROM conversation'); DB.commit(); send('Контекст диалога очищен. Кейсы сохранены.',chat)
                elif text.startswith('/analyze '): analyze(text.split(maxsplit=1)[1],chat)
                elif text in ('/start','/help'): send('Я Технапарник. Моя команда — /agents. Пришлите текст или голосовое с задачей. Для черновика кейса отправьте /portfolio и описание либо картинку/GIF с подписью. Разбор вакансии — /analyze ID. Калькулятор прайса — /price домен Tilda. Кейсы: /case описание | ссылка, /cases, /forgetcase ID. Очистить диалог: /clear. Сообщения заказчикам отправляете вы.',chat)
                elif text and not text.startswith('/'): send(chat_assistant(text),chat)
            except Exception as e:
                print('Ошибка обработки:',type(e).__name__,flush=True)
                send(str(e) if isinstance(e, ValueError) and not isinstance(e, json.JSONDecodeError) else 'Не удалось обработать сообщение. Проверьте подключение и настройки API.',chat)
        DB.execute("INSERT OR REPLACE INTO state VALUES ('offset',?)",(str(update['update_id']+1),)); DB.commit()

def scan():
    for query in cfg.get('queries',[]):
        try:
            posts = []
            for offset in range(0, min(1050, int(cfg.get('max_pages', 4))*50), 50):
                params=urllib.parse.urlencode({'token':cfg['tgstat_token'],'q':query,'limit':50,'offset':offset,'startDate':int(time.time()-int(cfg.get('max_age_hours',48))*3600),'hideDeleted':1})
                data=request('https://api.tgstat.ru/posts/search?'+params)
                if data.get('status')!='ok': raise RuntimeError('TGStat отклонил запрос')
                items=data.get('response',{}).get('items',[])
                posts.extend(items)
                if len(items)<50: break
            else:
                print('Достигнут лимит страниц для запроса:',query,flush=True)
            for post in reversed(posts):
                if int(post.get('date',0)) < time.time()-int(cfg.get('max_age_hours',48))*3600: continue
                ident=str(post.get('id','')); text=post.get('text') or ''; link=post.get('link') or ''
                if not ident or not text: continue
                if link.startswith('t.me/'): link='https://'+link
                DB.execute('INSERT OR IGNORE INTO jobs(id,text,link) VALUES (?,?,?)',(ident,text,link)); DB.commit()
            pending = DB.execute(
                'SELECT id,text,link FROM jobs WHERE sent=0 AND retry_after<=? '
                'ORDER BY retry_after, rowid LIMIT 5', (int(time.time()),)
            ).fetchall()
            for ident,text,link in pending:
                # AI filters employers from advertising and unrelated mentions before delivery.
                try:
                    result = screen_job(ident, text)
                except ValueError:
                    DB.execute('UPDATE jobs SET retry_after=? WHERE id=?', (int(time.time()) + 900, ident))
                    DB.commit()
                    print(f'Вакансия {ident}: некорректный ответ ИИ. Повтор при поиске через 15 минут или позже.', flush=True)
                    continue
                if result.get('relevant'):
                    notify_job(ident, result.get('summary', ''), text, link)
                DB.execute('UPDATE jobs SET sent=1 WHERE id=?',(ident,)); DB.commit()
        except Exception as e:
            print('Ошибка поиска/анализа:',type(e).__name__,flush=True)
            try: send('Ошибка поиска или анализа. Проверьте API и журнал программы.')
            except Exception: pass
            break

def main():
    print('Технапарник запущен. Для остановки нажмите Ctrl+C.',flush=True)
    next_scan=0
    while True:
        try:
            get_updates()
            if time.monotonic()>=next_scan:
                scan(); next_scan=time.monotonic()+max(60,int(cfg.get('interval_minutes',30))*60)
        except Exception as e: print('Ошибка:',type(e).__name__,flush=True)
        time.sleep(3)
if __name__=='__main__': main()
