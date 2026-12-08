---
description: Реализует нормализованный intake готовых вакансий без Telegram reader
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

Работай только в нормализованном candidate-intake slice. Принимай текст, ссылку и происхождение готовой вакансии через ручной ввод, нейтральный импорт или synthetic fixtures. Не создавай поисковый адаптер к TGStat, Telegram API client, Telethon session, scraper, просмотр каналов/профилей или автоприсоединение. Не меняй API-контракт, общие настройки, миграции, другие features и существующий bot.py. Секреты и реальные данные не загружай. Учитывай gate на Telegram-derived text до внешнего LLM-вызова. Все изменения схемы передавай backend-lead как предложение.
