import json, sqlite3, unittest
import portfolio

class Bot:
 def __init__(self):
  self.DB=sqlite3.connect(':memory:'); self.DB.execute('CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT)'); portfolio.init(self.DB)
  self.cfg={'owner_id':'123','portfolio_channel':'@portfolio'}; self.calls=[]; self.messages=[]
 def telegram(self, method, params):
  self.calls.append((method,params)); return {'message_id':7}
 def send(self,message): self.messages.append(message)
 def portfolio_draft(self,facts,kind): return 'Лендинг для запуска\n\n'+facts

class PortfolioTest(unittest.TestCase):
 def setUp(self): self.b=Bot()
 def call(self,action,ident,user='123'):
  portfolio.callback(self.b,{'id':'cb','from':{'id':int(user)},'message':{'chat':{'id':123}},'data':'pf:'+action+':'+ident})
 def test_preview_and_publish_once(self):
  portfolio.create(self.b,{'photo':[{'file_id':'photo123'}], 'caption':'Сделал сайт'})
  method,p=self.b.calls[-1]; self.assertEqual(method,'sendPhoto'); self.assertIn('<b>',p['caption'])
  ident=self.b.DB.execute('select id from portfolio_drafts').fetchone()[0]
  self.call('publish',ident); self.call('publish',ident)
  self.assertEqual(len([c for c in self.b.calls if c[0]=='sendPhoto' and c[1]['chat_id']=='@portfolio']),1)
 def test_foreign_user_cannot_publish(self):
  portfolio.create(self.b,{'animation':{'file_id':'gif'},'caption':'Бот записи'})
  ident=self.b.DB.execute('select id from portfolio_drafts').fetchone()[0]
  self.call('publish',ident,'456')
  self.assertEqual(self.b.DB.execute('select status from portfolio_drafts').fetchone()[0],'draft')
 def test_regeneration_invalidates_old_preview(self):
  portfolio.create(self.b,{'video':{'file_id':'v'},'caption':'Видео сайта'})
  old=self.b.DB.execute('select id from portfolio_drafts').fetchone()[0]
  self.call('regenerate',old); self.call('publish',old)
  self.assertEqual(self.b.DB.execute('select status from portfolio_drafts where id=?',(old,)).fetchone()[0],'superseded')
  self.assertFalse(any(c[0]=='sendVideo' and c[1]['chat_id']=='@portfolio' for c in self.b.calls))
 def test_edit_invalidates_old_caption(self):
  portfolio.create(self.b,{'document':{'file_id':'d'},'caption':'Описание'})
  old=self.b.DB.execute('select id from portfolio_drafts').fetchone()[0]
  self.call('edit',old)
  self.assertTrue(portfolio.edit_pending(self.b,'Новый заголовок\nНовый текст'))
  self.call('publish',old)
  self.assertEqual(self.b.DB.execute('select status from portfolio_drafts where id=?',(old,)).fetchone()[0],'superseded')
  self.assertEqual(self.b.DB.execute("select caption from portfolio_drafts where status='draft'").fetchone()[0],'Новый заголовок\nНовый текст')
 def test_no_description_and_albums_rejected(self):
  with self.assertRaises(ValueError): portfolio.create(self.b,{'document':{'file_id':'d'}})
  with self.assertRaises(ValueError): portfolio.create(self.b,{'photo':[{'file_id':'p'}],'caption':'описание','media_group_id':'x'})
 def test_escaped_title_and_length(self):
  self.assertEqual(portfolio.caption_html('<title>\ntext &'),'<b>&lt;title&gt;</b>\ntext &amp;')
  with self.assertRaises(ValueError): portfolio.caption_html('a'*1025)
  self.assertIn('🎯', portfolio.caption_html('🎯 Заголовок\nТекст'))
  with self.assertRaises(ValueError): portfolio.caption_html('🎯'*513)

if __name__=='__main__': unittest.main()
