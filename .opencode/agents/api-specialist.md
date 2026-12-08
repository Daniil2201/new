---
description: Реализует Agent API и атомарные переходы состояния в пределах выделенной области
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
    resource: "src/app/agent_api/**"
    effect: allow
  - action: edit
    resource: "tests/telegram_monitoring/agent_api/**"
    effect: allow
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

Работай только в src/app/agent_api и её тестах. Соблюдай api-contract.md. Роутер не импортирует другие features и не содержит SQL: используй локальный API repository/query layer или контрактную таблицу jobs. Claim и mark-replied атомарны и идемпотентны согласно контракту. Все маршруты защищены X-Agent-Key, сравнение constant-time, секрет из окружения и отсутствует в логах. Не добавляй endpoint отправки отклика и не раскрывай внутренние ошибки.
