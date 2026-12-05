"""Private Telegram widget for comparing rates in the owner's price list."""
import json
import re
import zlib
from pathlib import Path
from urllib.error import HTTPError

import knowledge

TEMPLATE = Path(__file__).with_name('estimate_widget.html')
LEVELS = ('Начальный', 'Средний', 'Профи')


def find_rates(path, query):
    rates = []
    for line in knowledge.prices(path, query, limit=6):
        category, service, *columns = line.split('\t')
        amounts = []
        for column in columns:
            amount = re.fullmatch(r'р\.\s*(\d[\d\s]*)', column.strip())
            if not amount:
                break
            amounts.append(int(''.join(amount[1].split())))
        if len(columns) == len(amounts) == 3 and 0 < amounts[0] <= amounts[1] <= amounts[2] <= 10**9:
            rates.append({'category': category.strip(), 'service': service.strip(), 'amounts': amounts})
    return rates


def as_html(rates):
    # JSON is embedded in a script element. Treat a custom price list as plain data.
    data = json.dumps(rates, ensure_ascii=True).replace('<', r'\u003c')
    widget = TEMPLATE.read_text(encoding='utf-8').replace('__RATES__', data)
    encoded = widget.encode('utf-8')
    if len(encoded) > 32768 or len(zlib.compress(encoded, 9)) > 4096:
        return None
    return widget


def deliver(chat, rates, reference, telegram, send, *, text_only=False):
    if not rates:
        send('В прайсе нет подходящей строки. Уточните услугу, например /price домен Tilda.', chat)
        return
    if not text_only:
        widget = as_html(rates)
        if widget:
            try:
                telegram('sendWidget', {
                    'chat_id': chat, 'html': widget,
                    'caption': 'Цены обычным сообщением — /price_text ' + reference[:120],
                })
                return
            except HTTPError as exc:
                if exc.code not in (400, 404):
                    raise
    entries = []
    for rate in rates:
        prices = ' · '.join(f'{level} {amount:,} ₽'.replace(',', ' ')
                            for level, amount in zip(LEVELS, rate['amounts']))
        entries.append(f"{rate['category']} · {rate['service']}\n{prices}")
    send('Цена за одну услугу по вашему прайсу\n\n' + '\n\n'.join(entries), chat)
