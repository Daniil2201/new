"""Local retrieval of scoping questions and search priorities for a technical specialist."""
import json
from pathlib import Path
import re
from typing import NamedTuple


class Topic(NamedTuple):
    title: str
    markers: str
    questions: str


TOPICS = {
    'psychology': Topic('Психологи и частные практики', r'психолог|психотерап|частн\w* практик',
        'Кто записывает клиента и как узнаёт свободные окна? Уточни перенос записи, отмену, оплату, уведомления и кто видит ответы анкеты. Для теста предложи вымышленные данные.'),
    'school': Topic('Онлайн-школы и клубы', r'getcourse|геткурс|геткорс|онлайн[- ]?(школ|клуб)|личн\w* кабинет|доступ\w* к (курсу|урок)',
        'Раздели оформление кабинета, наполнение уроков, доступ после оплаты и регулярное сопровождение. Уточни шаблоны, роли, число экранов/уроков, мобильную версию, продление подписки и инструкцию администратору. Для сопровождения выясни часы и период расчёта.'),
    'bots': Topic('Боты и воронки', r'salebot|сейл[зс]?бот|салебот|bothelp|ботхелп|ботхэлп|senler|сенлер|sambot|самбот|воронк|чат[- ]?бот|\bбот(?:а|ов|ы|у|ом)?\b',
        'Выясни канал, источник входа, что получает пользователь на каждой ветке, куда уходит заявка, условия оплаты и выдачи доступа. Для таймеров проверь часовой пояс, вход на границе времени, пропущенное событие и повторный вход. Обязательные и добровольные контакты различай.'),
    'web': Topic('Лендинги и сайты', r'tilda|тильд|лендинг|лэндинг|вайбкод|vibe.?cod|посадочн\w* страниц',
        'Уточни число страниц и адаптивов, готовность макетов и текстов, формы, передачу лидов, аналитику, домен и критерий запуска.'),
    'app': Topic('Telegram Mini App и MVP', r'mini[- ]?app|мини[- ]?(апп|прилож)|webapp|\bmvp\b|мвп',
        'Отдели функции первой версии от заглушек и будущих платформ. Уточни роли, согласия, историю пользователя, языки, события аналитики и кто даёт контент. Ссылку на референс не трактуй как согласованный объём.'),
    'migration': Topic('Перенос сайта и адресов', r'(?:перен[ео]с|переез[дж]|переех|миграци|смен[аиуы]|сменить|замен[аиуы]|поменять).{0,55}(?:сайт|сервер|хостинг|домен|адрес|url|урл)|(?:сайт|сервер|хостинг|домен|url|урл).{0,35}(?:переез|перен[ео]с|сменить)|редирект|перенаправлени.{0,14}(?:url|адрес)|\b301\b',
        'Сначала выясни, что меняется: хостинг, регистратор, DNS, домен или пути страниц. Спроси про CMS, доступы без передачи паролей, резервную копию, тестовый перенос, почту, HTTPS, карту старых/новых URL, приёмку и план возврата. Владелец знаком с принципом смены адресов, практика не подтверждена.'),
    'webinar': Topic('Вебинары и эфиры', r'вебинар|эфир|\bzoom\b|зум|bizon|бизон',
        'Раздели разработку регистрации/воронки и дежурство на эфире. Для регламента выдели ответственных, часовой пояс, репетицию, перенос/отмену, запись и рассылку. Отметь зависимость от решений организатора.'),
}
AUTOMATION = r'регистраци|напоминани|автоматизаци|автоворонк|оплат|интеграц|рассылк|подписк|анкет|выдач\w* доступ|запис\w* на (?:при[её]м|консультаци)'


def matches(text):
    return [key for key, topic in TOPICS.items() if re.search(topic.markers, text, re.I)]


def guidance(text):
    return {TOPICS[key].title: TOPICS[key].questions for key in matches(text)}


def priority(text):
    topics = set(matches(text))
    if 'migration' in topics:
        return 1, 'Перенос · проверить объём и опыт'
    if 'webinar' in topics:
        if re.search(AUTOMATION, text, re.I):
            return 3, 'Профильная задача'
        if not topics & {'web', 'app', 'bots'}:
            return 0, 'Сопровождение эфира · низкий приоритет'
    if topics & {'bots', 'school', 'psychology'}:
        return 3, 'Профильная задача'
    return 2, 'Проектная задача'


def query_params(query):
    if isinstance(query, str) and query.strip():
        return {'q': query}
    if isinstance(query, dict) and isinstance(query.get('q'), str) and query['q'].strip() and query.get('extendedSyntax') == 1:
        return {'q': query['q'], 'extendedSyntax': 1}
    raise ValueError('Проверьте элемент queries в config.json.')


def examples(topic=''):
    records = json.loads(Path(__file__).with_name('market_sources.json').read_text(encoding='utf-8'))
    topics = set(matches(topic))
    if topic:
        records = [r for r in records if topics.intersection(r['topics']) or
                   any(word.casefold() in r['description'].casefold() for word in topic.split() if len(word) > 3)]
    if not records:
        return 'По этой теме в подборке пока нет примеров. /market покажет всю подборку.'
    lines = ['Примеры с бирж · подборка на 6 декабря 2026 года. Суммы указаны в самих объявлениях. Ваш тариф берётся из прайса.']
    for row in records:
        lines.append(row['site']+' · '+row['type']+'\n'+row['description']+'\n'+row['url'])
    return '\n\n'.join(lines)
