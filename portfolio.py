"""One-media portfolio drafts and explicit, owner-only channel publication."""
import html, json, secrets

MEDIA = {'photo': ('sendPhoto','photo'), 'animation': ('sendAnimation','animation'),
         'video': ('sendVideo','video'), 'document': ('sendDocument','document')}

def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS portfolio_drafts (id TEXT PRIMARY KEY, kind TEXT, file_id TEXT, facts TEXT, caption TEXT, status TEXT, channel TEXT)')
    db.commit()

def identify(message):
    for kind in MEDIA:
        obj=message.get(kind)
        if obj: return kind, (obj[-1] if kind=='photo' else obj)['file_id']
    return None

def caption_html(text):
    text=text.strip()
    if not text or len(text.encode('utf-16-le'))//2 > 1024:
        raise ValueError('Подпись пустая или длиннее 1024 символов Telegram. Сократите текст.')
    title, sep, body=text.partition('\n')
    return '<b>'+html.escape(title)+'</b>'+('\n'+html.escape(body) if sep else '')

def markup(ident):
    return json.dumps({'inline_keyboard':[[{'text':'Опубликовать', 'callback_data':'pf:publish:'+ident}],
        [{'text':'Другой вариант', 'callback_data':'pf:regenerate:'+ident}, {'text':'Изменить текст', 'callback_data':'pf:edit:'+ident}], [{'text':'Удалить черновик','callback_data':'pf:delete:'+ident}]]},ensure_ascii=False)

def preview(bot, ident):
    row=bot.DB.execute('SELECT kind,file_id,caption,status FROM portfolio_drafts WHERE id=?',(ident,)).fetchone()
    if not row or row[3]!='draft': raise ValueError('Черновик недоступен.')
    method,field=MEDIA[row[0]]
    bot.send('Предпросмотр. Канал: '+str(bot.cfg.get('portfolio_channel') or 'не настроен')+'. Проверьте текст и нажмите кнопку под карточкой.')
    bot.telegram(method,{'chat_id':bot.cfg['owner_id'],field:row[1], 'caption':caption_html(row[2]),'parse_mode':'HTML','reply_markup':markup(ident)})

def create(bot,message):
    media=identify(message)
    if not media: raise ValueError('Пришлите фото, GIF, видео или файл с подписью о работе.')
    if message.get('media_group_id'): raise ValueError('Пока поддерживается один файл за раз, не альбом. Пришлите один файл с описанием.')
    facts=message.get('caption','').strip()
    if not facts: raise ValueError('Добавьте к файлу подпись: что это за работа и что вы сделали.')
    caption=bot.portfolio_draft(facts, media[0]); caption_html(caption)
    ident=secrets.token_hex(6)
    bot.DB.execute('INSERT INTO portfolio_drafts VALUES (?,?,?,?,?,?,?)',(ident,media[0],media[1],facts,caption,'draft','')); bot.DB.commit()
    preview(bot,ident)

def callback(bot,call):
    if str(call.get('from',{}).get('id')) != str(bot.cfg['owner_id']): return
    if str(call.get('message',{}).get('chat',{}).get('id')) != str(bot.cfg['owner_id']): return
    data=call.get('data','').split(':')
    if len(data)!=3 or data[0]!='pf': return
    _,action,ident=data
    bot.telegram('answerCallbackQuery',{'callback_query_id':call['id']})
    row=bot.DB.execute('SELECT kind,file_id,facts,caption,status,channel FROM portfolio_drafts WHERE id=?',(ident,)).fetchone()
    if not row or row[4]!='draft':
        bot.send('Этот черновик уже обработан или недоступен.'); return
    if action=='edit':
        bot.DB.execute("INSERT OR REPLACE INTO state VALUES ('portfolio_edit',?)",(ident,)); bot.DB.commit()
        bot.send('Пришлите готовую подпись одним сообщением. Первая строка станет заголовком. Для отмены отправьте /cancel.')
        return
    if action=='delete':
        bot.DB.execute('UPDATE portfolio_drafts SET status=? WHERE id=?',('deleted',ident)); bot.DB.commit(); bot.send('Черновик удалён.'); return
    if action=='regenerate':
        caption=bot.portfolio_draft(row[2],row[0]); caption_html(caption)
        # A fresh draft invalidates old buttons, so an earlier preview can never publish a different text.
        new_id=secrets.token_hex(6)
        bot.DB.execute('UPDATE portfolio_drafts SET status=? WHERE id=?',('superseded',ident))
        bot.DB.execute('INSERT INTO portfolio_drafts VALUES (?,?,?,?,?,?,?)',(new_id,row[0],row[1],row[2],caption,'draft','')); bot.DB.commit()
        preview(bot,new_id); return
    if action!='publish': return
    channel=str(bot.cfg.get('portfolio_channel','')).strip()
    if not channel:
        bot.send('Не указан канал. Добавьте PORTFOLIO_CHANNEL=@username или числовой ID канала в .env, перезапустите бота и повторите.'); return
    # Lock before sending. A timeout may mean Telegram accepted the post; never retry automatically.
    cur=bot.DB.execute("UPDATE portfolio_drafts SET status='publishing',channel=? WHERE id=? AND status='draft'",(channel,ident)); bot.DB.commit()
    if cur.rowcount != 1: return
    method,field=MEDIA[row[0]]
    try:
        result=bot.telegram(method,{'chat_id':channel,field:row[1],'caption':caption_html(row[3]),'parse_mode':'HTML'})
    except Exception:
        bot.DB.execute("UPDATE portfolio_drafts SET status='uncertain' WHERE id=?",(ident,)); bot.DB.commit()
        bot.send('Не удалось подтвердить публикацию. Проверьте канал: сообщение могло быть отправлено. Для повторной попытки создайте новый черновик.'); return
    bot.DB.execute("UPDATE portfolio_drafts SET status='published' WHERE id=?",(ident,)); bot.DB.commit()
    link=('https://t.me/'+channel[1:]+'/'+str(result['message_id'])) if channel.startswith('@') else ''
    bot.send('Опубликовано.'+ (' '+link if link else ' Проверьте канал.'))


def edit_pending(bot, text):
    row=bot.DB.execute("SELECT value FROM state WHERE key='portfolio_edit'").fetchone()
    if not row: return False
    ident=row[0]
    if text=='/cancel':
        bot.DB.execute("DELETE FROM state WHERE key='portfolio_edit'"); bot.DB.commit(); bot.send('Редактирование отменено.'); return True
    original=bot.DB.execute('SELECT kind,file_id,facts,status FROM portfolio_drafts WHERE id=?',(ident,)).fetchone()
    if not original or original[3]!='draft':
        bot.DB.execute("DELETE FROM state WHERE key='portfolio_edit'"); bot.DB.commit(); bot.send('Этот черновик больше недоступен.'); return True
    caption_html(text)
    new_id=secrets.token_hex(6)
    bot.DB.execute("UPDATE portfolio_drafts SET status='superseded' WHERE id=?",(ident,))
    bot.DB.execute('INSERT INTO portfolio_drafts VALUES (?,?,?,?,?,?,?)',(new_id,original[0],original[1],original[2],text,'draft',''))
    bot.DB.execute("DELETE FROM state WHERE key='portfolio_edit'"); bot.DB.commit()
    preview(bot,new_id); return True
