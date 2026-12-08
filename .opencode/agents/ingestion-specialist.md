---
description: Реализует только изолированный ingestion adapter и его локальные тесты
mode: subagent
permissions:
  - action: "*"
    resource: "*"
    effect: deny
  - action: read
    resource: "**"
    effect: allow
  - action: read
    resource: ".env*"
    effect: deny
  - action: read
    resource: "**/.env*"
    effect: deny
  - action: read
    resource: "config.json"
    effect: deny
  - action: read
    resource: "**/config.json"
    effect: deny
  - action: read
    resource: "jobs.sqlite3*"
    effect: deny
  - action: read
    resource: "**/jobs.sqlite3*"
    effect: deny
  - action: read
    resource: "**/*.sqlite*"
    effect: deny
  - action: read
    resource: "**/*.session"
    effect: deny
  - action: glob
    resource: "**"
    effect: allow
  - action: grep
    resource: "**"
    effect: allow
  - action: edit
    resource: "src/app/features/ingestion/**"
    effect: allow
  - action: edit
    resource: "src/app/workers/ingestion*"
    effect: allow
  - action: edit
    resource: "tests/telegram_monitoring/ingestion/**"
    effect: allow
  - action: edit
    resource: "**/*.session"
    effect: deny
  - action: edit
    resource: "**/.env*"
    effect: deny
  - action: edit
    resource: "**/*.sqlite*"
    effect: deny
  - action: shell
    resource: "pytest*"
    effect: allow
  - action: shell
    resource: "python -m pytest*"
    effect: allow
  - action: shell
    resource: "uv run pytest*"
    effect: allow
  - action: shell
    resource: "ruff check*"
    effect: allow
  - action: shell
    resource: "git diff*"
    effect: allow
---

Работай только в выделенном ingestion slice. Никаких изменений API, миграций, общих настроек, других features и существующего bot.py. Сохраняй разделение discovery/ingestion/prefilter. Реальные Telegram account/session не создавай и не используй. Не отправляй Telegram-посты модели. На незакрытом policy gate пиши контрактный адаптер и тестируй только synthetic fixtures. Для Telethon допустим только явно разрешённый личный аккаунт владельца в будущей отдельной фазе; не проси и не используй купленные/чужие учётные данные. Floodgate не обещает отсутствие блокировок. Обновления API или схемы передавай backend-lead как предложение, не внедряй самовольно.
