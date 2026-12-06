import importlib.util
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class JobRetryTest(unittest.TestCase):
    def test_bad_reply_does_not_starve_queue_and_retries_after_delay(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('bot.py', 'config.example.json', 'prices.txt'):
                shutil.copy(ROOT / name, root / name)
            (root / '.env').write_text('OWNER_ID=123\nTELEGRAM_TOKEN=test\nTGSTAT_TOKEN=test\nAPINEX_API_KEY=test\n')
            legacy = sqlite3.connect(root / 'jobs.sqlite3')
            with legacy:
                legacy.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, text TEXT, link TEXT, sent INTEGER DEFAULT 0)')
                legacy.executemany('INSERT INTO jobs(id,text,link) VALUES (?,?,?)',
                                   [(str(i), 'post '+str(i), '') for i in range(6)])
            legacy.close()

            spec = importlib.util.spec_from_file_location('retry_test_bot', root / 'bot.py')
            bot = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bot)
            self.addCleanup(bot.DB.close)
            bot.cfg['queries'] = ['search one', 'search two']
            recovered = False
            attempts = []

            def api(url, data=None, headers=None):
                if url.startswith('https://api.tgstat.ru/'):
                    return {'status': 'ok', 'response': {'items': []}}
                ident = json.loads(data)['messages'][-1]['content'].rsplit('post ', 1)[1]
                attempts.append(ident)
                content = '{"relevant":true,"summary":"Тестовая вакансия"}' if recovered or ident == '5' else '[]'
                return {'choices': [{'message': {'content': content}}]}

            with patch.object(bot, 'request', api), patch.object(bot, 'notify_job') as notify:
                with patch.object(bot.time, 'time', return_value=1000):
                    bot.scan()
                    bot.scan()
                self.assertEqual(attempts, list('012345'))
                self.assertEqual([call.args[0] for call in notify.call_args_list], ['5'])
                recovered = True
                with patch.object(bot.time, 'time', return_value=1900):
                    bot.scan()
                self.assertEqual(attempts, list('01234501234'))
                self.assertEqual(bot.DB.execute('select count(*) from jobs where sent=1').fetchone()[0], 6)
