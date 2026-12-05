import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import estimate_widget

ROOT = Path(__file__).resolve().parents[1]


class EstimateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for file in ('bot.py', 'config.example.json', 'prices.txt'):
            shutil.copy(ROOT / file, root / file)
        (root / '.env').write_text('OWNER_ID=123\nTELEGRAM_TOKEN=test\nAPINEX_API_KEY=test\nTGSTAT_TOKEN=test\n')
        spec = importlib.util.spec_from_file_location('estimate_test_bot', root / 'bot.py')
        self.bot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bot)
        self.addCleanup(self.bot.DB.close)

    def test_notification_to_owner_widget(self):
        self.bot.DB.execute("INSERT INTO jobs(id,text) VALUES ('235','домен Tilda')")
        with patch.object(self.bot, 'telegram') as api:
            self.bot.notify_job('235', 'Домен', 'домен Tilda', 'https://t.me/work/1')
            markup = json.loads(api.call_args.args[1]['reply_markup'])
            action = markup['inline_keyboard'][0][1]['callback_data']
            callback = {'id': 'tap', 'data': action, 'from': {'id': 123},
                        'message': {'chat': {'id': 123, 'type': 'private'}}}
            self.bot.job_action(callback)
            method, params = api.call_args.args
            self.assertEqual((method, params['chat_id']), ('sendWidget', 123))
            self.assertIn('[2500, 5000, 6000]', params['html'])
            self.assertIn('/price_text 235', params['caption'])
            api.reset_mock()
            callback['from']['id'] = 999
            self.bot.job_action(callback)
            api.assert_not_called()

    def test_unsupported_method_returns_price_text(self):
        error = HTTPError('', 404, 'Unknown method', {}, None)
        with patch.object(self.bot, 'telegram', side_effect=error), patch.object(self.bot, 'send') as send:
            self.bot.price_card(123, 'домен Tilda')
            self.assertIn('Начальный 2 500 ₽', send.call_args.args[0])

    def test_no_result_and_text_only_skip_widget(self):
        with patch.object(self.bot, 'telegram') as api, patch.object(self.bot, 'send') as send:
            self.bot.price_card(123, 'астрономия')
            self.assertIn('нет подходящей строки', send.call_args.args[0])
            self.bot.price_card(123, 'вебинар', text_only=True)
            self.assertIn('Проведение одного вебинара', send.call_args.args[0])
            api.assert_not_called()

    def test_template_preserves_script_boundary(self):
        widget = estimate_widget.as_html([{'service': '</script><img src=x>', 'amounts': [1, 2, 3]}])
        self.assertEqual(widget.count('</script>'), 1)
