# Контракты данных и очередей

Таблицы — межпроцессная граница между features. Первая версия принимает готовую карточку вакансии через ручной ввод, нейтральный импорт или synthetic fixture. Сервисное ядро не читает Telegram напрямую. Конкретный ORM не фиксируется; миграции и SQL-ограничения являются источником истины.

## Источник кандидата

### candidate_sources

Не хранить Telegram-каналы как список для обхода в MVP. Реестр описывает только подключённые локальные входы:
- id;
- source_type: manual, import, external_feed, synthetic;
- display_name;
- enabled;
- configuration_ref без секретов;
- created_at, updated_at.

Будущий channel_context source не включать без отдельного RFC и policy gate.

## Исходная карточка

### raw_messages

Имя сохранено из исходного контракта; это нейтральная запись входного объявления, а не утверждение о прямом чтении Telegram.

Поля:
- id: внутренний первичный ключ или UUID;
- source_id: candidate_sources.id;
- external_id: ID вакансии у источника, nullable;
- source_channel: отображаемое название канала, nullable;
- text: исходное нормализованное описание;
- link: permalink, nullable;
- published_at, received_at: UTC;
- content_hash: для дедупликации;
- source_metadata: минимальные несекретные поля происхождения;
- status: new, awaiting_review, queued, ignored, processed, failed;
- created_at, updated_at, expires_at.

Уникальность: (source_id, external_id), если external_id доступен. Иначе дедупликация по нормализованной ссылке и content_hash. Текст ограничен по длине. Лишние данные автора/подписчиков не собирать. Установить TTL до реального intake.

## Очередь анализа

### llm_tasks

Prefilter создаёт задачу только после прохождения AI/data gate. Пока gate не закрыт, intake сохраняет candidate в awaiting_review, и LLM-задача не создаётся. Тип задачи: classify, analyze_scope, draft_reply. Повторный запуск одной и той же версии input/profile не плодит дубликаты.

Поля:
- id: UUID;
- raw_message_id;
- task_type;
- input_version и profile_version;
- status: pending, processing, retry_wait, succeeded, dead_letter, skipped;
- attempts, available_at, locked_at, worker_id;
- last_error_code: безопасный код ошибки без содержимого или секретов;
- created_at, updated_at.

Worker захватывает задачу транзакционно с lease, выполняет сетевой вызов вне транзакции и записывает результат. Истёкший lease позволяет ограниченно повторить работу.

### llm_results

Поля:
- id: UUID;
- task_id: UNIQUE;
- relevant: bool;
- reason: короткое обоснование только по фактам вакансии;
- urgency: high, medium, low;
- platforms: JSON-массив нормализованных платформ;
- fit: strong, partial или poor;
- matched_services: идентификаторы услуг из каталога;
- skill_status: verified, basic, not_tested или excluded;
- scope_summary, assumptions, estimated_hours_min/max: nullable;
- price_list_ref, minimum_price: nullable до выбора однозначной строки;
- clarifying_questions: JSON-массив;
- reply_draft и selling_offer: nullable;
- warnings: JSON-массив, включая неясности по навыку/сроку;
- model_provider, model_id, prompt_version, schema_version;
- created_at.

Не хранить chain-of-thought, ключи, полный системный prompt или лишний сырой контекст. reason — короткое основание решения, не скрытые рассуждения.

## Профиль владельца и база знаний

В первой версии источники истины — действующие файлы проекта: прайс, подтверждённые кейсы, skills и knowledge. При реализации определить безопасный read-only adapter или версионируемую проекцию в БД. Не менять существующий прайс и не копировать значения в prompt вручную.

Каждый фрагмент профиля имеет origin/version и тип: service, skill_level, case, price_item, instruction. Навык со статусом not_tested не может быть превращён моделью в verified. При отсутствии кейса reply draft не утверждает, что такая работа уже выполнялась.

## Jobs и состояния

### jobs

Создаётся для релевантных обработанных карточек.

Поля:
- id: UUID, API job_id;
- raw_message_id: UNIQUE;
- llm_result_id;
- status: pending, agent_taken, replied, expired, rejected;
- created_at, updated_at, claimed_at, replied_at, expires_at.

Transitions: pending → agent_taken → replied. Pending можно закрыть как expired/rejected отдельным локальным действием. Повтор claim после agent_taken и повтор mark-replied после replied идемпотентны. Запрещённые переходы — HTTP 409.

## Уведомления

### notification_outbox

Transactional outbox отправляет владельцу короткую карточку через существующий UI, если owner notification включён. Держать event_id, job_id, attempts, available_at, sent_at и safe_error_code. Уведомление ссылается на сохранённый job. Не отправлять сообщения работодателю или незапрошенные бонусы потенциальным клиентам.

## Миграции и индексы

- Все feature-таблицы создаются версионируемыми миграциями.
- Включить foreign keys, WAL, busy timeout и короткие транзакции.
- Индексы: raw_messages.status + received_at; llm_tasks.status + available_at; jobs.status + urgency + created_at; outbox.status + available_at.
- Worker отклоняет несовместимую версию БД.
- TTL и каскад удаления должны быть проверяемыми.
- Любое изменение контракта сопровождается миграцией и обновлением api-contract.md.
