"""Local lexical retrieval of owner-confirmed cases and price rows."""
import re, json, sqlite3

ALIASES = {'тильда':'tilda','тилда':'tilda','геткурс':'getcourse','геткурсе':'getcourse',
           'геткурса':'getcourse','салебот':'salebot','сейлбот':'salebot','бизон':'bizon',
           'лендинг':'лендинг','лендинга':'лендинг','бота':'бот','ботов':'бот','боты':'бот',
           'вебинара':'вебинар','вебинары':'вебинар','школы':'школа','школу':'школа'}
STOP={'для','или','как','что','это','нужно','нужен','сделать','настройка','создание','ищу','проект','работа','работы','работ','при','через','если','под','мне','меня','вам','все','она','его','этом','который','and','the','with','для','мой'}
def tokens(text):
    words=re.findall(r'[a-zа-яё0-9]+',text.lower())
    return {ALIASES.get(w,w)[:7] for w in words if len(w)>2 and w not in STOP}

def score(query, text):
    q=tokens(query); d=tokens(text)
    if not q: return 0
    return len(q & d)

def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY AUTOINCREMENT, facts TEXT NOT NULL, link TEXT NOT NULL DEFAULT "", active INTEGER NOT NULL DEFAULT 1)')
    db.execute('CREATE TABLE IF NOT EXISTS conversation (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, text TEXT NOT NULL)')
    db.commit()

def add_case(db, facts, link=''):
    if len(facts.strip()) < 10: raise ValueError('Опишите подтверждённый кейс подробнее: минимум 10 символов.')
    if len(facts)>4000 or len(link)>500: raise ValueError('Слишком длинное описание кейса или ссылка.')
    cur=db.execute('INSERT INTO cases (facts,link) VALUES (?,?)',(facts.strip(),link.strip())); db.commit(); return cur.lastrowid

def cases(db, query, limit=3):
    rows=db.execute('SELECT id,facts,link FROM cases WHERE active=1').fetchall()
    ranked=sorted(((score(query,r[1]),r) for r in rows),key=lambda x:(-x[0],-x[1][0]))
    return [r for s,r in ranked if s>0][:limit]

def prices(path, query, limit=8):
    rows=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        parts=line.split('\t')
        if len(parts)>=5 and 'р.' in line:
            sc=score(query,parts[0]+' '+parts[1])
            if sc: rows.append((sc,line.strip()))
    rows.sort(key=lambda x:-x[0]); return [line for _,line in rows[:limit]]

def context(db,path,query):
    matches=prices(path,query)
    cs=cases(db,query)
    p='\n'.join(matches) if matches else 'Нет совпадения: цену определить после уточнения.'
    c='\n'.join('[Кейс %s] %s%s' % (r[0],r[1],(' Ссылка: '+r[2]) if r[2] else '') for r in cs) if cs else 'Нет подтверждённых подходящих кейсов.'
    return 'НАЙДЕННЫЕ СТРОКИ ПРАЙСА (начальный / средний / профи):\n'+p+'\n\nПОДТВЕРЖДЁННЫЕ КЕЙСЫ:\n'+c

def history(db,limit=6):
    rows=db.execute('SELECT role,text FROM conversation ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    return [{'role':r,'content':t} for r,t in reversed(rows)]

def remember(db,user,answer):
    db.executemany('INSERT INTO conversation(role,text) VALUES (?,?)',[('user',user[:4000]),('assistant',answer[:4000])])
    db.execute('DELETE FROM conversation WHERE id NOT IN (SELECT id FROM conversation ORDER BY id DESC LIMIT 20)'); db.commit()
