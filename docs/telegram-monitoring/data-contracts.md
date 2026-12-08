# Контракты данных и очередей

Этот документ задаёт совместные таблицы как границы взаимодействия между feature-процессами. Модули не вызывают service или model друг друга напрямую. Конкретный тип ORM не является частью контракта; миграции и SQL-ограничения являются источником истины.

## Каналы

### channels

Назначение: сиды Discovery, найденные кандидаты и разрешённые для мониторинга источники.

Поля:
- id: внутренний первичный ключ.
- source_key: стабильный ID или нормализованный username; UNIQUE.
- title, username, permalink: минимальные публичные метаданные.
- discovered_by: tg_atlas, telegram_parser, manual или другой зарегистрированный adapter.
- status: new, approved, rejected, paused.
- is_seed: bool.
- last_discovered_at, created_at, updated_at.
- approval_note: необязательная заметка владельца.

Новое значение всегда получает new. Discovery не активирует мониторинг автоматически. Ingestion обрабатывает только approved и не paused.

## Исходные сообщения

### raw_messages

Поля:
- id: UUID или целое внутреннее значение.
- channel_id: внешний ключ на channels.id.
- message_id: идентификатор публикации у источника.
- text: текст публикации, длина ограничена конфигурацией.
- link: permalink, nullable.
- published_at, fetched_at: UTC.
- source_adapter: идентификатор адаптера.
- content_hash: для дедупликации.
- status: new, queued, ignored, processed, failed.
- created_at, updated_at.

Уникальность: (channel_id, message_id). Повторная загрузка обновляет доступные метаданные, но не создаёт вторую запись и не повторяет уже завершённую классификацию без явной reprocess-команды.

Исключить raw-разметку, список участников, личные сообщения, приватные/закрытые группы и ненужные персональные данные. Хранение ограничено TTL, установленным в настройках.

## Очередь классификации

### llm_tasks

Создаётся Prefilter только после разрешения AI/data gate. Если gate не пройден, сообщения остаются локальными для ручной проверки, а задачи для внешней модели не создаются.

Поля:
- id: UUID.
- raw_message_id: UNIQUE внешний ключ на raw_messages.id.
- status: pending, processing, retry_wait, succeeded, dead_letter, skipped.
- attempts, available_at, locked_at, worker_id.
- last_error_code: ограниченный безопасный код ошибки без содержимого текста и ключей.
- created_at, updated_at.

Worker выбирает доступные задачи транзакционно, устанавливает lease и обрабатывает ограниченное число попыток. Вызов сети выполняется вне транзакции. По окончании worker записывает результат или запланированную повторную попытку. Истёкший lease позволяет безопасно вернуть задачу в очередь.

### llm_results

Поля:
- id: UUID.
- task_id: UNIQUE внешний ключ на llm_tasks.id.
- relevant: bool.
- reason: короткое обоснование на языке объявления.
- urgency: high, medium, low.
- platforms: JSON-массив нормализованных платформ.
- confidence: необязательное число 0..1, если провайдер и схема поддерживают; не использовать как единственный критерий.
- model_provider, model_id: фактически использованные значения.
- prompt_version, schema_version.
- created_at.

В таблицу не сохранять chain-of-thought, скрытые рассуждения, ключи и полный prompt. reason содержит краткое наблюдаемое обоснование.

## Лиды

### jobs

Создаётся только для релевантных сообщений после успешной валидации llm_results. Один исходный пост может создать не более одной активной вакансии.

Поля:
- id: UUID и API job_id.
- raw_message_id: UNIQUE внешний ключ.
- llm_result_id: внешний ключ.
- status: pending, agent_taken, replied, expired, rejected.
- created_at, updated_at, claimed_at, replied_at, expires_at.
- status_version или аналогичная защита от устаревшей записи.

Нормативные transitions:
- pending → agent_taken;
- agent_taken → replied;
- pending → expired или rejected;
- agent_taken → expired допускается только по отдельной административной процедуре, которая не скрывает работу потребителя.
- Запрещённые переходы возвращают API 409 или остаются неисполняемыми внутри worker.

## Уведомления

### notification_outbox

Transactional outbox гарантирует, что уведомление о созданной вакансии не теряется между записью job и отправкой сообщения в личный бот владельца. Содержит event_id, job_id, status, attempts, available_at, sent_at и safe_error_code.

В outbox хранится ссылка на job, а не отдельная копия сообщения. Перед отправкой строится короткий текст по API/репозиторию уведомлений. Повторная доставка идемпотентна по event_id. Никаких сообщений в канал источника или автору публикации.

## Миграции и версии

- Миграция создаёт все таблицы, внешние ключи, уникальные индексы и индексы очередей.
- Каждая миграция имеет версию и обратимый путь, если данные позволяют.
- Worker отклоняет несовместимую версию схемы и пишет безопасную ошибку.
- Менять статус или смысл поля без миграции и обновления API-контракта нельзя.

## Индексы и дедупликация

Индексы требуются для:
- channels.status + is_seed;
- raw_messages.channel_id + published_at;
- raw_messages.status + fetched_at;
- llm_tasks.status + available_at;
- jobs.status + urgency + created_at;
- notification_outbox.status + available_at.

Дедупликация при Discovery — по source_key. При Ingestion — по каналу и message_id, с content_hash как дополнительной проверкой. При jobs — UNIQUE raw_message_id. Все workers обязаны быть повторно запускаемыми.
