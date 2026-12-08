# Контракт Agent API

Версия контракта: v1. API предоставляет готовый анализ владельцу или его существующему боту. Сервис не подключается к Telegram, не читает каналы и не отправляет автоотклики.

Все маршруты требуют X-Agent-Key из локального окружения; ключ нельзя хранить в исходниках или журналировать. Первый запуск слушает только 127.0.0.1.

## Общие правила

- JSON и UTF-8. Время в ISO 8601 UTC.
- job_id — непрогнозируемый UUID.
- Не включать личные контакты автора без отдельного обоснования.
- limit по умолчанию 10, допустимый диапазон 1–100.
- urgency: high, medium, low. Порядок выдачи: high, medium, low; внутри уровня — сначала старые.
- platform enum: getcourse, salebot, bothelp, tilda, bizon, amocrm, zoom, other.
- Выдавать только релевантные и уже обработанные jobs со статусом pending.

## POST /agent/intake

Принимает готовую карточку вакансии от владельца или нейтрального локального импорта. Endpoint не ищет вакансии и не открывает переданную ссылку. Он сохраняет текст и provenance, затем ставит обработку в очередь, если для этого input пройден AI/data gate.

Тело запроса:

    {
      "text": "Описание задачи",
      "source_type": "manual",
      "source_label": "Импорт владельца",
      "link": null,
      "published_at": null
    }

source_type: manual, import или external_feed. Значение synthetic разрешено только в тестовом окружении. text обязателен, ограничен лимитом настройки; link и published_at необязательны. Сервис никогда не скачивает link автоматически. Для внешнего feed адаптер передаёт уже полученный текст и помечает источник.

Заголовок Idempotency-Key предотвращает дубли при повторном запросе. При первом принятии вернуть HTTP 202:

    {"candidate_id": "UUID", "status": "accepted"}

Повтор того же ключа с тем же payload возвращает существующий candidate без повторной LLM-задачи. Повтор с другим payload возвращает HTTP 409. Невалидная схема — HTTP 422. Если обработка такого источника пока не разрешена, можно принять и сохранить карточку в статусе awaiting_review, но нельзя отправлять её во внешний LLM.

## GET /agent/jobs

Query: limit и необязательный urgency.

Успешный ответ — массив JSON-объектов напрямую:

    [
      {
        "job_id": "UUID",
        "source_channel": "@channel_name",
        "message_text": "Текст объявления",
        "link": "https://t.me/channel_name/123",
        "urgency": "high",
        "platforms": ["getcourse", "salebot"],
        "llm_reason": "Автор ищет исполнителя для настройки воронки.",
        "status": "pending",
        "assistant_analysis": {
          "fit": "partial",
          "matched_services": ["comment_keyword_bot"],
          "skill_status": "not_tested",
          "scope_summary": "Настроить цепочку выдачи бонуса после ключевого слова.",
          "assumptions": ["Доступ к текущему проекту предоставляет заказчик."],
          "estimated_hours": null,
          "price_estimate": {
            "currency": "RUB",
            "minimum_from_initial_tier": null,
            "price_list_ref": "строка прайса",
            "final_quote_requires_clarification": true
          },
          "clarifying_questions": ["На какой платформе опубликованы комментарии?"],
          "reply_draft": "Короткий черновик ответа…",
          "selling_offer": "Короткое предложение результата…",
          "warnings": []
        }
      }
    ]

Поля source_channel и link могут быть null для ручного описания. В примере сумма равна null, потому что она зависит от выбранной строки прайса. В production её подставляет только детерминированная логика из действующего прайса, а не модель.

assistant_analysis:
- fit: strong или partial для выдаваемых лидов;
- matched_services: service IDs из текущего каталога;
- skill_status: verified, basic или not_tested; excluded не выдаётся как рекомендация;
- estimated_hours: nullable диапазон с предположениями, если данных достаточно;
- price_estimate: начальный минимум из прайса, либо null и запрос уточнений;
- clarifying_questions: неизвестные, влияющие на scope/цену;
- reply_draft и selling_offer: черновики только из подтверждённых фактов;
- warnings: риск непроверенного навыка, миграции/доступа, неоднозначной цены и т.д.

Нельзя придумывать опыт, гарантии, сроки, кейсы или цену. При нехватке данных агент просит уточнение. Для новых/непроверенных навыков предлагается ограниченный пилот, без утверждения о выполненном кейсе.

Пустой результат — HTTP 200 и пустой массив.

## POST /agent/jobs/{job_id}/claim

Пустое тело. Атомарно меняет pending на agent_taken. Повтор после agent_taken идемпотентен и возвращает HTTP 200. Статус replied — HTTP 409. Несуществующий job — HTTP 404.

Ответ:

    {"job_id": "UUID", "status": "agent_taken"}

## POST /agent/jobs/{job_id}/mark-replied

Фиксирует, что владелец сам отправил ответ; сервис ничего не отправляет. Меняет agent_taken на replied. Повтор после replied идемпотентен. Для pending — HTTP 409; неизвестный job — HTTP 404.

Ответ:

    {"job_id": "UUID", "status": "replied"}

## GET /agent/health

Возвращает только агрегаты:

    {"status": "ok", "queued_jobs": 4}

queued_jobs — количество pending jobs. При проблеме SQLite — HTTP 503 без traceback, текстов вакансий и путей.

## Ошибки и безопасность

- Неверный или отсутствующий ключ: HTTP 401 и одинаковое внешнее сообщение.
- Неверные query/UUID: HTTP 422.
- Недопустимый статус: HTTP 409.
- Не найден job: HTTP 404.
- Временная недоступность: HTTP 503.
- Все маршруты защищены X-Agent-Key, в том числе health.
- Сравнивать ключ constant-time; не журналировать заголовок.
- Публичный доступ только за TLS reverse proxy, с CORS allowlist и дополнительной аутентификацией.
- В API v1 нет маршрута подключения аккаунта/канала, чтения постов или отправки ответа работодателю.
