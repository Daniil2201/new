import importlib.util, json, pathlib, shutil, tempfile, unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
class AgentTests(unittest.TestCase):
 def test_sources_and_history_reach_model(self):
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t)
   for name in ('bot.py','config.example.json','prices.txt'): shutil.copy(ROOT/name,p/name)
   (p/'.env').write_text('TELEGRAM_TOKEN=abc\nOWNER_ID=123\nTGSTAT_TOKEN=abc\nAPINEX_API_KEY=abc\n')
   spec=importlib.util.spec_from_file_location('test_agent_bot',p/'bot.py'); bot=importlib.util.module_from_spec(spec); spec.loader.exec_module(bot)
   bot.knowledge.add_case(bot.DB,'Настроил GetCourse и загрузил уроки','https://t.me/works/1')
   requests=[]
   def mock(url,data,headers):
    requests.append(json.loads(data)); return {'choices':[{'message':{'content':'Ответ'}}]}
   with patch.object(bot,'request',mock):
    bot.chat_assistant('Сколько стоит GetCourse?')
    bot.chat_assistant('А что ещё?')
   self.assertIn('загрузил уроки',requests[0]['messages'][-1]['content'])
   self.assertEqual(requests[1]['messages'][0]['role'],'system')
   self.assertEqual(requests[1]['messages'][1]['role'],'user')
   self.assertIn('загрузил уроки',requests[1]['messages'][-1]['content'])

if __name__=='__main__': unittest.main()
