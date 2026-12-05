import sqlite3, tempfile, unittest
from pathlib import Path
import knowledge

class KnowledgeTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:'); knowledge.init(self.db)
 def test_retrieval_only_matching_confirmed_cases(self):
  a=knowledge.add_case(self.db,'Настроил геткурс для онлайн школы','https://t.me/work/1')
  knowledge.add_case(self.db,'Собрал лендинг на Tilda')
  rows=knowledge.cases(self.db,'нужен специалист GetCourse для школы')
  self.assertEqual([x[0] for x in rows],[a])
  self.db.execute('UPDATE cases SET active=0 WHERE id=?',(a,)); self.assertEqual(knowledge.cases(self.db,'GetCourse'),[])
 def test_price_search_and_no_match(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'prices'; p.write_text('Сайты\tПодключение домена на Tilda\tр.2 500\tр.5 000\tр.6 000\n',encoding='utf-8')
   self.assertEqual(len(knowledge.prices(p,'нужна тильда')),1)
   self.assertIn('цену определить после уточнения',knowledge.context(self.db,p,'зоология'))
 def test_history_bounded_and_clear(self):
  for i in range(12): knowledge.remember(self.db,'вопрос '+str(i),'ответ '+str(i))
  self.assertEqual(len(knowledge.history(self.db)),6)
  self.assertEqual(self.db.execute('select count(*) from conversation').fetchone()[0],20)
  self.db.execute('delete from conversation'); self.assertEqual(knowledge.history(self.db),[])
 def test_no_invented_case_for_unmatched_query(self):
  knowledge.add_case(self.db,'Провёл вебинар на Zoom')
  self.assertEqual(knowledge.cases(self.db,'разработать мобильное приложение'),[])

if __name__=='__main__': unittest.main()
