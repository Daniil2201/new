import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import Mock

from agents import Team
import knowledge

ROOT = Path(__file__).resolve().parents[1]


class SpecialistTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        knowledge.init(self.db)
        self.model = Mock()
        self.team = Team(self.model, self.db, ROOT / 'prices.txt')

    def test_scout_has_only_the_post_and_checks_boolean(self):
        self.model.return_value = '{"relevant":"false","summary":"Реклама"}'
        with self.assertRaises(ValueError):
            self.team.screen('Оказываю услуги Tilda')
        messages, _ = self.model.call_args.args
        self.assertEqual(messages[-1], {'role': 'user', 'content': 'Оказываю услуги Tilda'})
        self.assertEqual(messages[0]['role'], 'system')
        self.assertEqual(len(messages), 2)

    def test_estimate_uses_tariff_and_passes_only_confirmed_sources_to_writer(self):
        job = 'Подключить домен на Tilda'
        case = knowledge.add_case(self.db, 'Подключил домен Tilda', 'https://t.me/works/1')
        knowledge.add_case(self.db, 'Провёл вебинар на Zoom')
        self.model.return_value = '{"rate_id":1,"scope":"Домен Tilda","question":"Есть ли доступ к DNS?","price":5}'
        estimate = self.team.estimate(job)
        self.assertIn('Начальный 2 500 ₽', estimate['estimate'])
        self.assertIn('Профи 6 000 ₽', estimate['estimate'])
        self.model.return_value = json.dumps({'case_id': case, 'response': 'Проверю DNS.', 'offer': 'Проверю открытие сайта.'})
        _, offer = self.team.draft_reply(job, estimate)
        context = json.loads(self.model.call_args.args[0][-1]['content'])
        self.assertEqual(context['смета'], estimate)
        self.assertEqual(context['кейсы'], [{'id': case, 'факты': 'Подключил домен Tilda'}])
        self.assertTrue(offer.endswith('https://t.me/works/1'))

    def test_unknown_scope_and_invalid_ids(self):
        self.model.return_value = '{"rate_id":null,"scope":"Новая задача","question":"Какой объём?"}'
        estimate = self.team.estimate('астрономия')
        self.assertEqual(estimate['estimate'], 'После уточнения объёма.')
        for ident in (1, -1, True):
            self.model.return_value = json.dumps({'rate_id': ident, 'scope': 'задача', 'question': 'объём?'})
            with self.assertRaises(ValueError):
                self.team.estimate('астрономия')
        self.model.return_value = '{"case_id":99,"response":"Отклик","offer":"Предложение"}'
        with self.assertRaises(ValueError):
            self.team.draft_reply('астрономия', estimate)

    def test_overlong_caption_gets_one_new_attempt(self):
        self.model.side_effect = ['Длинный заголовок' * 8 + '\nОсновной текст', '🤖 Запись\nЗаявка идёт в таблицу.']
        self.assertEqual(self.team.caption('Запись через бота', 'animation'), '🤖 Запись\nЗаявка идёт в таблицу.')
        self.assertEqual(self.model.call_count, 2)

    def test_private_conversation_and_rates_do_not_leak_into_caption(self):
        knowledge.remember(self.db, 'Личные заметки', 'Личный ответ')
        knowledge.add_case(self.db, 'Подключил оплату в Salebot')
        self.model.return_value = '🤖 Запись на встречу\nЗаявки из бота попадают в таблицу.'
        self.team.caption('Заявки из Salebot идут в таблицу', 'animation')
        messages, _ = self.model.call_args.args
        self.assertEqual(json.loads(messages[-1]['content']),
                         {'формат': 'animation', 'заметка': 'Заявки из Salebot идут в таблицу'})
        self.assertEqual(len(messages), 2)
