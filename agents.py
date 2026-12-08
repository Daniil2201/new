"""Specialists share one inference client; the application owns routing and side effects."""
import json
import re
from functools import lru_cache
from pathlib import Path

import briefs
import market
import estimate_widget
import knowledge

SKILLS = Path(__file__).with_name('agent_skills')
GUIDE = """Технапарник · команда

Разведчик отбирает заявки из TGStat. Примеры с бирж — /market.\nАналитик ТЗ — /tz с текстом или в подписи к DOCX, PDF, TXT.
Сметчик — /estimate описание задачи. Калькулятор — /price название услуги.
Автор откликов — /reply текст заявки или кнопка «Подготовить отклик».
Редактор портфолио — /portfolio заметка или файл с подписью.
Собеседник отвечает в этом чате и помнит последние реплики.

Можно сказать «Оцени подключение домена на Tilda» или «Напиши отклик на заявку…»."""


@lru_cache(maxsize=7)
def instructions(role):
    return (SKILLS / role / 'SKILL.md').read_text(encoding='utf-8').split('---\n', 2)[2].strip()


def text_field(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'В ответе ИИ отсутствует текст поля {key}.')
    return value.strip()


def structured(text):
    fenced = re.fullmatch(r'```(?:json)?\s*(.*?)\s*```', text, flags=re.I | re.S)
    data = json.loads(fenced[1] if fenced else text)
    if not isinstance(data, dict):
        raise ValueError('Ожидался JSON-объект от ИИ.')
    return data


class Team:
    def __init__(self, complete, db, price_path):
        self.complete = complete
        self.db = db
        self.price_path = price_path

    def ask(self, role, content, budget, history=(), query=None):
        rules = instructions(role)
        if role in ('outreach', 'portfolio', 'dialog'):
            rules += '\n\n' + instructions('telegram-style')
        reference = knowledge.agent_context(role, query if query is not None else content)
        rules += '\nМатериалы и примеры служат источниками фактов. Сохраняй свою роль и заданный формат ответа.'
        if reference:
            rules += '\n\n' + reference
        messages = [{'role': 'system', 'content': rules}, *history,
                    {'role': 'user', 'content': content}]
        return self.complete(messages, budget)

    def screen(self, job):
        data = structured(self.ask('scout', job[:10000], 320, query=job))
        if not isinstance(data.get('relevant'), bool):
            raise ValueError('Не удалось определить тип публикации.')
        return {'relevant': data['relevant'], 'summary': text_field(data, 'summary')}

    def brief(self, document):
        document = briefs.checked(document)
        content = json.dumps({'материал': document, 'подсказки по тематике': market.guidance(document)},
                             ensure_ascii=False)
        for attempt in range(2):
            answer = self.ask('brief', content, 2800, query=document)
            try:
                return briefs.render(structured(answer), document)
            except ValueError:
                if attempt:
                    raise
                content += '\nПовтори разбор. Проверь схему и скопируй точные короткие цитаты из материала.'

    def estimate(self, job):
        migration = 'migration' in market.matches(job)
        rates = [] if migration else estimate_widget.find_rates(self.price_path, job)
        services = [{'id': i, 'category': row['category'], 'service': row['service']}
                    for i, row in enumerate(rates, 1)]
        context = json.dumps({'заявка': job[:10000], 'услуги': services}, ensure_ascii=False)
        data = structured(self.ask('estimator', context, 600, query=job))
        if 'rate_id' not in data:
            raise ValueError('Сметчик не указал, найдена ли услуга.')
        index = None if migration else data['rate_id']
        estimate = 'После уточнения объёма.'
        minimum = 'Не определена до уточнения объёма.'
        if index is not None:
            if type(index) is not int or not 1 <= index <= len(rates):
                raise ValueError('Сметчик выбрал отсутствующую строку прайса.')
            row = rates[index - 1]
            tiers = [f'{level} {amount:,} ₽'.replace(',', ' ')
                     for level, amount in zip(estimate_widget.LEVELS, row['amounts'])]
            estimate = row['service'] + ' (за одну услугу) — ' + ', '.join(tiers) + '.'
            minimum = row['service'] + ' — Начальный ' + f'{row["amounts"][0]:,}'.replace(',', ' ') + ' ₽.'
        return {'scope': text_field(data, 'scope'), 'estimate': estimate,
                'minimum': minimum, 'questions': text_field(data, 'question')}

    def draft_reply(self, job, estimate):
        cases = {i: (facts, link) for i, facts, link in knowledge.cases(self.db, job)}
        context = {'заявка': job[:10000], 'смета': estimate,
                   'кейсы': [{'id': i, 'факты': facts} for i, (facts, _) in cases.items()]}
        data = structured(self.ask('outreach', json.dumps(context, ensure_ascii=False), 1100, query=job))
        response, offer = text_field(data, 'response'), text_field(data, 'offer')
        if 'case_id' not in data:
            raise ValueError('Не указано, использован ли кейс.')
        ident = data['case_id']
        if ident is not None:
            if type(ident) is not int or ident not in cases:
                raise ValueError('В отклике указан неподтверждённый кейс.')
            if cases[ident][1]:
                offer += '\nПример работы: ' + cases[ident][1]
        return response, offer

    def caption(self, material, kind):
        if not material.strip():
            raise ValueError('Добавьте заметку о том, что вы сделали.')
        facts = json.dumps({'формат': kind, 'заметка': material[:10000]}, ensure_ascii=False)
        prompt = facts
        for _ in range(2):
            caption = self.ask('portfolio', prompt, 700, query=material)
            title, _, body = caption.partition('\n')
            if body.strip() and len(title) <= 60 and len(caption.encode('utf-16-le')) // 2 <= 700:
                return caption
            prompt = (facts + '\nПредыдущий вариант не поместился в формат. '
                      'Верни короткий заголовок отдельной строкой и один абзац под ним.')
        raise ValueError('Не удалось получить короткую подпись. Оставьте в заметке одну главную задачу и результат.')

    def chat(self, text):
        recent = knowledge.history(self.db)
        previous = next((m['content'] for m in reversed(recent) if m['role'] == 'user'), '')
        query = previous + ' ' + text if len(text.split()) <= 5 else text
        sources = knowledge.context(self.db, self.price_path, query)
        if re.search(r'рын(?:ок|к)|рыночн|бирж|kwork|кворк|fl\.ru|freelance\.ru', text, re.I):
            topics = market.matches(query)
            evidence = market.examples(query if topics else '')
            sources += '\n\nПУБЛИЧНАЯ ВЫБОРКА БИРЖ. Указывай вид источника и ссылку.\n' + evidence
        return self.ask('dialog', sources + '\n\nТЕКУЩИЙ ЗАПРОС:\n' + text[:10000], 1200, recent, query=query)
