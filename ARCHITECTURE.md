# Архитектура

```mermaid
flowchart TD
  A[Official MAX Bot API / synthetic fixture] --> B[Collector + durable cursor]
  B --> C[(Raw message store + revisions)]
  C --> D[Parser + evidence + review queue]
  D --> E[(Normalized measurements)]
  E --> F[Approved rules and statistical detectors]
  F --> G[Review-required event]
  G --> H[Local Ollama explanation]
  H --> I[Outbox / operator review]
  C --> J[Daily archive + manifest + EML]
  E --> K[Versioned WellMonitor adapter]
  I --> L[MAX alerts / mini-app after authorization]
```

## Реализовано
- CLI, встроенный синтетический fixture; ограничение на DEMO chat IDs и mid; SQL placeholders, transactional insert, duplicate conflict -> error; raw сохраняется отдельно.
- Парсер одного куста/скважины на сообщение, давления/температуры/объём и расход. Сомнительные строки целиком идут на review. Нормализация MPa, C, L/h и L с исходной единицей. Время замера в PoC равно времени сообщения; не считать это производственной семантикой.
- Правила DEMO: >=10% изменение MPa, 6*MAD по 5 предыдущим временам. MAD=0/недостаточно истории -> не применять статистическое правило. Не технологические уставки. Все сигналы REVIEW_REQUIRED.
- Mock AI и opt-in Ollama HTTP loopback only; в LLM передаются только вычисленные факты; комментарий не влияет на решение, отмечен unverified.
- Суточный отчёт 02:00 предыдущего дня—02:00 текущего дня по UTC+5, полуоткрытый интервал. TXT/JSON/ZIP/EML/manifest, отдельно JSON на чат. Извлечение истории предшествующего окна для baseline. EML не отправляется.

## Целевая архитектура (не реализовано)
- MAX transport: исходящий HTTPS через доверенный CA; фиксированный host; разрешённые chat IDs; update ID/cursor сохранять после транзакции; retry/backoff, rate-limit, дедупликация, безопасный webhook secret, отсутствие параллельного polling. Gap detection и сверка истории; отдельный статус COMPLETE только при доказанной полноте. Не подтверждать полноту по одному ответу API. Правки/удаления с журналом версий и утверждённой retention policy.
- Данные: PostgreSQL, tenant/chat ACL, шифрование, резервные копии, миграции, канонические идентификаторы объектов и единицы. Время фактического замера отличается от публикации. Разделить замеры разных датчиков, режимов, источников; исключить неоднозначные и повторные значения.
- Аналитика: baseline по объекту/датчику/режиму, approved rules, data-quality flags, обучение/оценка на размеченных данных без утечки будущего. HSE не подменять автоматикой. Модель не управляет оборудованием.
- Диалог: только разрешённые read-only запросы к параметризованным сервисным методам; ответы со ссылками на chat_id/mid; не давать LLM произвольный SQL или tools. RAG позже для утверждённых документов.
- Отправка: transactional outbox с idempotency key (report date, recipient, version), SMTP/API только по allowlist, ручная проверка/подтверждение перед первым пилотом, retries with backoff, доставка/ошибки раздельно. 07:00 scheduler, восстановление пропущенного запуска. EML stub сейчас.
- WellMonitor 3.0: versioned JSON mapping adapter, отдельный контракт и dry-run; не изменять существующие репозитории. Mini App: MAX Bridge, server-side initData verification, RBAC, same-origin API, React/MAX UI; не имеет самостоятельного доступа к чатам.

## Release 1.0 RC

Официальный MAX → Collector → SQLite revisions и marker → согласованный снимок периода → файлы и EML → журнал доставки. Консоль и webhook работают на loopback, внешний прокси пилота выставляет только маршрут webhook. Scheduler восстанавливает ограниченное число пропущенных отчётов. Директории Mock и Live не разделяют сохранённые события. Старый раздел «Реализовано» выше описывает Stage 00. PostgreSQL, аналитика и внешние ассистенты не входят в базовый релиз.
