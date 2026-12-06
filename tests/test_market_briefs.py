import importlib.util
import json
import shutil
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import agents
import briefs
import market

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = 'Нужен бот записи на консультацию. Мобильное приложение позже.'
REPORT = {'kind': 'brief', 'goal': 'Запись на консультацию', 'scope': ['Бот записи'],
          'later': ['Мобильное приложение'], 'acceptance': ['Предлагаю проверить успешную запись'],
          'questions': ['Кто ведёт календарь?'], 'quotes': ['Нужен бот записи на консультацию.'],
          'readiness': 'Нужна информация о календаре.'}


class BriefTest(unittest.TestCase):
    def test_extract_docx_including_table_and_media_note(self):
        buf = BytesIO()
        xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        p = '<w:p><w:r><w:t>{}</w:t></w:r></w:p>'
        xml += p.format('Задача') + '<w:tbl><w:tr><w:tc>' + p.format('Проверка') + '</w:tc></w:tr></w:tbl></w:body></w:document>'
        with ZipFile(buf, 'w') as archive:
            archive.writestr('word/document.xml', xml)
            archive.writestr('word/media/test.png', b'')
        text, note = briefs.extract('brief.DOCX', buf.getvalue())
        self.assertEqual(text, 'Задача\nПроверка')
        self.assertIn('графика', note)

    def test_text_formats_and_limits(self):
        self.assertEqual(briefs.extract('тз.txt', DOCUMENT.encode('utf-8-sig')), (DOCUMENT, ''))
        for filename, data in [('doc.docx', b'bad'), ('picture.gif', b'GIF'),
                               ('empty.txt', b'  '), ('long.txt', b'a' * (briefs.MAX_CHARS + 1))]:
            with self.assertRaises(ValueError):
                briefs.extract(filename, data)
        with patch('briefs.subprocess.run', side_effect=FileNotFoundError), self.assertRaisesRegex(ValueError, 'Poppler'):
            briefs.extract('brief.pdf', b'pdf')

    def test_scoped_retrieval_and_citation_retry(self):
        complete = Mock(side_effect=[json.dumps(dict(REPORT, quotes=['Выдуманная цитата'])), json.dumps(REPORT)])
        team = agents.Team(complete, None, ROOT / 'prices.txt')
        report = team.brief(DOCUMENT)
        self.assertIn('«Нужен бот записи на консультацию.»', report)
        self.assertIn('Отложено', report)
        context = json.loads(complete.call_args_list[0].args[0][-1]['content'])
        self.assertIn('Боты и воронки', context['подсказки по тематике'])
        self.assertNotIn('Перенос сайта и адресов', context['подсказки по тематике'])
        for bad in (dict(REPORT, kind='job'), dict(REPORT, quotes=[]), dict(REPORT, scope='бот')):
            with self.assertRaises(ValueError):
                briefs.render(bad, DOCUMENT)

    def test_search_priority_and_exact_rates(self):
        self.assertLess(market.priority('Онлайн-школе нужен модератор Zoom')[0],
                        market.priority('Нужен бот регистрации на вебинар в BotHelp')[0])
        self.assertEqual(market.priority('Перенести сайт на другой сервер')[0], 1)
        complete = Mock(return_value='{"rate_id":1,"scope":"Миграция","question":"Какая CMS?"}')
        estimate = agents.Team(complete, None, ROOT/'prices.txt').estimate('Перенести сайт и сменить URL')
        self.assertEqual(estimate['estimate'], 'После уточнения объёма.')
        self.assertIn('10 000 ₽', market.examples('психологам'))
        self.assertNotIn('WordPress', market.examples('психологам'))


class BotEntryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name in ('bot.py', 'config.example.json', 'prices.txt'):
            shutil.copy(ROOT / name, root / name)
        (root/'.env').write_text('OWNER_ID=123\nTELEGRAM_TOKEN=test\nTGSTAT_TOKEN=test\nAPINEX_API_KEY=test\n')
        spec = importlib.util.spec_from_file_location('brief_test_bot', root / 'bot.py')
        self.bot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bot)
        self.addCleanup(self.bot.DB.close)

    def test_owner_file_routed_to_analyst_and_portfolio_preserved(self):
        bot = self.bot
        file = {'document': {'file_name': 'brief.txt', 'file_id': 'f'}, 'caption': '/tz'}
        messages = [dict(file, chat={'id': 999}), dict(file, chat={'id': 123})]
        updates = [{'message': m, 'update_id': i} for i, m in enumerate(messages)]
        def telegram(method, params):
            if method == 'getUpdates':
                return updates
            self.assertEqual(method, 'getFile')
            return {'file_path': 'documents/file_3.txt'}
        with patch.object(bot, 'telegram', side_effect=telegram), patch.object(bot, 'send') as send, \
                patch.object(bot.urllib.request, 'urlopen', return_value=BytesIO(DOCUMENT.encode())) as download, \
                patch.object(bot.team, 'complete', return_value=json.dumps(REPORT)) as model:
            bot.get_updates()
        download.assert_called_once()
        model.assert_called_once()
        self.assertIn('Готовность к оценке', send.call_args.args[0])
        self.assertFalse(bot.handle_brief(dict(file, caption='Вот мой кейс'), 123))
        self.assertEqual(bot.DB.execute('select count(*) from portfolio_drafts').fetchone()[0], 0)
        self.assertEqual(bot.DB.execute('select count(*) from cases').fetchone()[0], 0)

    def test_followup_cancel_and_scan_order(self):
        bot = self.bot
        with patch.object(bot, 'send'), patch.object(bot, 'deliver_brief') as deliver:
            bot.handle_brief({'text': '/tz'}, 123)
            bot.handle_brief({'text': '/cancel'}, 123)
            self.assertFalse(bot.handle_brief({'text': DOCUMENT}, 123))
            bot.handle_brief({'text': '/tz'}, 123)
            bot.handle_brief({'text': DOCUMENT}, 123)
            deliver.assert_called_once_with(DOCUMENT, 123, '')
        bot.cfg['queries'] = ['старая фраза', {'q': '(бот|воронка)', 'extendedSyntax': 1}]
        urls = []
        def request(url):
            urls.append(url)
            item = (len(urls), 'Нужен модератор Zoom' if len(urls) == 1 else 'Психологу нужен бот записи')
            return {'status': 'ok', 'response': {'items': [{'id': item[0], 'date': 2000, 'text': item[1]}]}}
        with patch.object(bot, 'request', request), patch.object(bot.time, 'time', return_value=2000), \
                patch.object(bot, 'screen_job', return_value={'relevant': True, 'summary': 'Заявка'}), \
                patch.object(bot, 'notify_job') as notify:
            bot.scan()
        self.assertNotIn('extendedSyntax', urls[0])
        self.assertIn('extendedSyntax=1', urls[1])
        self.assertEqual([call.args[0] for call in notify.call_args_list], ['2', '1'])
