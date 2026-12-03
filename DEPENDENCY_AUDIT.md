# DEPENDENCY AUDIT — 03.12.2026

Статус: PARTIAL_STATIC_AUDIT / NOT_APPROVED. Все 18 репозиториев: метаданные, дерево файлов и выборочные исходники (обычно первые 100 строк) или конфигурации прочитаны через GitHub connector. Для двух справочников исходного runtime нет. Последний commit default branch и его дата зафиксированы отдельно. Чтение файлов шло по default branch, а не по SHA: атомарное совпадение ревизий не доказано. Число open items GitHub может включать PR. Наличие тестов не равно их успешному выполнению. Нет полного CVE/SCA, SBOM, сканирования секретов, выполнения сторонних программ, проверки всех лицензий зависимостей, runtime API/сетевого теста. Клонирование заблокировано DNS; скрипт воспроизведения приложен. Указанные риски не являются доказанными эксплойтами. Ни один сторонний файл не скопирован в код PoC. Версия commit означает непроверенный номер релиза, указан SHA.

## max-messenger/max-botapi-python

- Ревизия: [4a286baa06d3](https://github.com/max-messenger/max-botapi-python/commit/4a286baa06d38f2db9f7244d94f89508743f8fee); дата коммита: 2025-07-30; версия: 0.9.4.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [maxapi/connection/base.py](https://github.com/max-messenger/max-botapi-python/blob/4a286baa06d38f2db9f7244d94f89508743f8fee/maxapi/connection/base.py), [maxapi/methods/get_messages.py](https://github.com/max-messenger/max-botapi-python/blob/4a286baa06d38f2db9f7244d94f89508743f8fee/maxapi/methods/get_messages.py), [pyproject.toml](https://github.com/max-messenger/max-botapi-python/blob/4a286baa06d38f2db9f7244d94f89508743f8fee/pyproject.toml), [maxapi/bot.py](https://github.com/max-messenger/max-botapi-python/blob/4a286baa06d38f2db9f7244d94f89508743f8fee/maxapi/bot.py).
- Зависимости: aiohttp, Pydantic, magic_filter, aiofiles, puremagic; FastAPI/uvicorn optional.
- Тесты/CI: Нет в дереве; открытые элементы: 1. [Issues](https://github.com/max-messenger/max-botapi-python/issues).
- Решение: **Исключить текущую ревизию**.
- Вывод (структура, совместимость, сеть и риски): API_URL=botapi.max.ru; from_time/to_time и секунды против from/to и миллисекунд в текущей документации. Примеры есть, код требует контрактных тестов. Сетевой клиент MAX; не запускался.

## max-messenger/max-agents-skill

- Ревизия: [22b2eb9dc9c8](https://github.com/max-messenger/max-agents-skill/commit/22b2eb9dc9c80c153b2d99e29ecfaaf0bfe75693); дата коммита: 2026-10-15; версия: commit.
- Лицензия: Apache-2.0. Не юридическое заключение.
- Просмотренные файлы: [SKILL.md](https://github.com/max-messenger/max-agents-skill/blob/22b2eb9dc9c80c153b2d99e29ecfaaf0bfe75693/SKILL.md).
- Зависимости: Документация, не runtime.
- Тесты/CI: Нет; открытые элементы: 0. [Issues](https://github.com/max-messenger/max-agents-skill/issues).
- Решение: **Использовать как справочник**.
- Вывод (структура, совместимость, сеть и риски): Указывает platform-api2.max.ru, Authorization, доверенный CA и взаимоисключающие режимы. Проверка документации датирована 21.09.2026. Сторонние команды не исполнялись.

## goduni/maxpanel

- Ревизия: [3d225bfec676](https://github.com/goduni/maxpanel/commit/3d225bfec676de43f231a480b85cfe55cfc7b36a); дата коммита: 2026-03-18; версия: commit.
- Лицензия: BSL 1.1. Не юридическое заключение.
- Просмотренные файлы: [LICENSE](https://github.com/goduni/maxpanel/blob/3d225bfec676de43f231a480b85cfe55cfc7b36a/LICENSE), [backend/src/handlers/bot_chats.rs](https://github.com/goduni/maxpanel/blob/3d225bfec676de43f231a480b85cfe55cfc7b36a/backend/src/handlers/bot_chats.rs).
- Зависимости: Rust/Axum, React, PostgreSQL, Docker (структура дерева).
- Тесты/CI: backend/tests; открытые элементы: 0. [Issues](https://github.com/goduni/maxpanel/issues).
- Решение: **Только архитектурный ориентир**.
- Вывод (структура, совместимость, сеть и риски): LICENSE допускает internal business purposes, ограничивает коммерческое распространение; смена лицензии через 3 года. HistoryQuery и проверка прав видны в коде; исходящий MAX API и корректность пагинации не проверены полностью. Не переносить код без согласования.

## aiomaxdev/aiomax

- Ревизия: [089793330354](https://github.com/aiomaxdev/aiomax/commit/089793330354045f44077f4aa6624c4e28b9d3b5); дата коммита: 2026-04-04; версия: 0.1.8.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [aiomax/api_methods/get_messages.py](https://github.com/aiomaxdev/aiomax/blob/089793330354045f44077f4aa6624c4e28b9d3b5/aiomax/api_methods/get_messages.py), [pyproject.toml](https://github.com/aiomaxdev/aiomax/blob/089793330354045f44077f4aa6624c4e28b9d3b5/pyproject.toml).
- Зависимости: aiohttp, Pydantic.
- Тесты/CI: Publish workflow, тесты не обнаружены; открытые элементы: 1. [Issues](https://github.com/aiomaxdev/aiomax/issues).
- Решение: **Кандидат после контрактного теста**.
- Вывод (структура, совместимость, сеть и риски): GET messages формирует from/to и count; базовый URL и auth требуют проверки. Issue #3 CallbackButton KeyError intent. Документация сайта заявлена; локальный клиент, сеть MAX.

## Fgeeha/base-max-bot

- Ревизия: [a68c7926eecd](https://github.com/Fgeeha/base-max-bot/commit/a68c7926eecd766f5fbe5539b47e2aacb31d9929); дата коммита: 2026-06-03; версия: 0.1.0.
- Лицензия: Не подтверждена. Не юридическое заключение.
- Просмотренные файлы: [app/bot/handlers/broadcast.py](https://github.com/Fgeeha/base-max-bot/blob/a68c7926eecd766f5fbe5539b47e2aacb31d9929/app/bot/handlers/broadcast.py), [pyproject.toml](https://github.com/Fgeeha/base-max-bot/blob/a68c7926eecd766f5fbe5539b47e2aacb31d9929/pyproject.toml).
- Зависимости: maxapi[webhook], SQLAlchemy, asyncpg, Alembic, aiosmtplib.
- Тесты/CI: tests, CI; открытые элементы: 0. [Issues](https://github.com/Fgeeha/base-max-bot/issues).
- Решение: **Только идеи; не копировать**.
- Вывод (структура, совместимость, сеть и риски): Роутер рассылки с IsAdmin и подтверждением. SMTP и MAX — исходящая сеть. Версия SDK >=1.1.0 отличается от проверенного maxapi 0.9.4; нужны тесты. LICENSE отсутствует в дереве; не считать свободным кодом.

## belkovskyy/max_bot_rag

- Ревизия: [d8b75bad2c94](https://github.com/belkovskyy/max_bot_rag/commit/d8b75bad2c94d569676a4a560167ac25f2754290); дата коммита: 2026-09-06; версия: commit.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [DataFrame/rag/decision.py](https://github.com/belkovskyy/max_bot_rag/blob/d8b75bad2c94d569676a4a560167ac25f2754290/DataFrame/rag/decision.py), [requirements.txt](https://github.com/belkovskyy/max_bot_rag/blob/d8b75bad2c94d569676a4a560167ac25f2754290/requirements.txt).
- Зависимости: maxapi, aiohttp, brotli; Qdrant по структуре/описанию.
- Тесты/CI: Не обнаружены; открытые элементы: 0. [Issues](https://github.com/belkovskyy/max_bot_rag/issues).
- Решение: **Ориентир для отказа от ответа/RAG**.
- Вывод (структура, совместимость, сеть и риски): DecisionPolicy фильтрует нерелевантные запросы. Не переносить целиком: RAG и сбор истории различны. Корневые зависимости не закреплены. Эмбеддинги, загрузки моделей и egress проверить до запуска.

## ollama/ollama

- Ревизия: [83931ae4ee5d](https://github.com/ollama/ollama/commit/83931ae4ee5d076569667582edf7fc2d53491623); дата коммита: 2026-12-03; версия: commit.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [api/client.go](https://github.com/ollama/ollama/blob/83931ae4ee5d076569667582edf7fc2d53491623/api/client.go).
- Зависимости: Go; Dockerfile; Windows source.
- Тесты/CI: CI и тесты; открытые элементы: 4920. [Issues](https://github.com/ollama/ollama/issues).
- Решение: **Целевой локальный runtime**.
- Вывод (структура, совместимость, сеть и риски): Клиент использует HTTP, OLLAMA_HOST, auth. Runtime способен обращаться к облаку/реестрам; модель и её лицензия отдельны. Issue #20121 про launch chatgpt и изменение Codex config; не использовать launch. Не установлен в среде.

## ollama/ollama-python

- Ревизия: [ce6491ebdb3c](https://github.com/ollama/ollama-python/commit/ce6491ebdb3c8f78246253b66bfc3fe6c07812db); дата коммита: 2026-12-01; версия: VCS dynamic.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [ollama/_client.py](https://github.com/ollama/ollama-python/blob/ce6491ebdb3c8f78246253b66bfc3fe6c07812db/ollama/_client.py), [pyproject.toml](https://github.com/ollama/ollama-python/blob/ce6491ebdb3c8f78246253b66bfc3fe6c07812db/pyproject.toml).
- Зависимости: httpx, Pydantic.
- Тесты/CI: tests, CI; открытые элементы: 266. [Issues](https://github.com/ollama/ollama-python/issues).
- Решение: **Кандидат runtime SDK**.
- Вывод (структура, совместимость, сеть и риски): Есть web search/fetch типы; BaseClient по умолчанию follow_redirects=True. Нужен ограниченный loopback transport и запрет tools/cloud. В PoC только stdlib HTTP контракт; SDK не установлен.

## MissiaL/openclaw-max-plus

- Ревизия: [a6aeb3b0396b](https://github.com/MissiaL/openclaw-max-plus/commit/a6aeb3b0396b490c2b467b855712361b8ef9a9b0); дата коммита: 2026-12-03; версия: 0.7.3.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [src/api.ts](https://github.com/MissiaL/openclaw-max-plus/blob/a6aeb3b0396b490c2b467b855712361b8ef9a9b0/src/api.ts), [package.json](https://github.com/MissiaL/openclaw-max-plus/blob/a6aeb3b0396b490c2b467b855712361b8ef9a9b0/package.json).
- Зависимости: OpenClaw >=2026.10.4, Zod, Node.
- Тесты/CI: Vitest, scripts; открытые элементы: 0. [Issues](https://github.com/MissiaL/openclaw-max-plus/issues).
- Решение: **Отложить, референс MAX транспорта**.
- Вывод (структура, совместимость, сеть и риски): Текущий API, переопределяемый baseUrl и встроенное доверие CA; риск неконтролируемого egress и агентских инструментов, требуется аудит trust chain. Не использовать как гарантированный архив.

## alexeyavdey/openclaw-max-messenger

- Ревизия: [45fce95bf913](https://github.com/alexeyavdey/openclaw-max-messenger/commit/45fce95bf91309d4e49a28560fceb7268c350537); дата коммита: 2026-09-15; версия: 0.6.0.
- Лицензия: MIT (package.json). Не юридическое заключение.
- Просмотренные файлы: [src/polling.ts](https://github.com/alexeyavdey/openclaw-max-messenger/blob/45fce95bf91309d4e49a28560fceb7268c350537/src/polling.ts), [package.json](https://github.com/alexeyavdey/openclaw-max-messenger/blob/45fce95bf91309d4e49a28560fceb7268c350537/package.json).
- Зависимости: @maxhub/max-bot-api ^0.3.1, OpenClaw, Node.
- Тесты/CI: Vitest; открытые элементы: 1. [Issues](https://github.com/alexeyavdey/openclaw-max-messenger/issues).
- Решение: **Отложить**.
- Вывод (структура, совместимость, сеть и риски): По умолчанию события message_created и bot_started; недостаточно для журнала правок/удалений. Issue #1 token unknown. Media URLs и доступ агента требуют контроля; отдельного LICENSE в дереве нет.

## pfrankov/n8n-nodes-max

- Ревизия: [19687d7cae74](https://github.com/pfrankov/n8n-nodes-max/commit/19687d7cae746dcd1a98637a80d214f1de861644); дата коммита: 2026-10-23; версия: commit.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [credentials/MaxApi.credentials.ts](https://github.com/pfrankov/n8n-nodes-max/blob/19687d7cae746dcd1a98637a80d214f1de861644/credentials/MaxApi.credentials.ts), [nodes/Max/MaxApiCompatibility.ts](https://github.com/pfrankov/n8n-nodes-max/blob/19687d7cae746dcd1a98637a80d214f1de861644/nodes/Max/MaxApiCompatibility.ts).
- Зависимости: n8n-workflow, TypeScript (точное дерево зависимостей не проверено).
- Тесты/CI: Jest/CI; открытые элементы: 0. [Issues](https://github.com/pfrankov/n8n-nodes-max/issues).
- Решение: **Кандидат для отдельного n8n пилота**.
- Вывод (структура, совместимость, сеть и риски): Текущий host, Authorization; имеется опасный ignoreSslIssues=false по умолчанию — оставить запрещённым. Обработка временной недоступности вложений. Не устанавливать community node без проверки.

## n8n-io/self-hosted-ai-starter-kit

- Ревизия: [662bd8892476](https://github.com/n8n-io/self-hosted-ai-starter-kit/commit/662bd8892476b41d9084417a569cc84013354674); дата коммита: 2026-07-23; версия: commit.
- Лицензия: Apache-2.0 (шаблон). Не юридическое заключение.
- Просмотренные файлы: [docker-compose.yml](https://github.com/n8n-io/self-hosted-ai-starter-kit/blob/662bd8892476b41d9084417a569cc84013354674/docker-compose.yml).
- Зависимости: n8n, PostgreSQL, Ollama, Qdrant.
- Тесты/CI: Не обнаружены; открытые элементы: 7. [Issues](https://github.com/n8n-io/self-hosted-ai-starter-kit/issues).
- Решение: **Референс deployment**.
- Вывод (структура, совместимость, сеть и риски): Compose использует :latest, открывает 11434/5678, скачивает llama3.2, импортирует demo workflows/credentials. Не запускать без закрепления образов, loopback/ACL и проверки лицензий сервисов (n8n отдельно).

## arundo/adtk

- Ревизия: [6041f5b9a41a](https://github.com/arundo/adtk/commit/6041f5b9a41a57263d8988bdc26a2dfc7ad675c2); дата коммита: 2020-04-17; версия: commit.
- Лицензия: MPL-2.0. Не юридическое заключение.
- Просмотренные файлы: [src/adtk/detector/_detector_1d.py](https://github.com/arundo/adtk/blob/6041f5b9a41a57263d8988bdc26a2dfc7ad675c2/src/adtk/detector/_detector_1d.py).
- Зависимости: numpy, pandas, scipy, sklearn.
- Тесты/CI: tests; открытые элементы: 53. [Issues](https://github.com/arundo/adtk/issues).
- Решение: **Отложить; baseline сравнить позже**.
- Вывод (структура, совместимость, сеть и риски): Issue #161 Series.iteritems и #160 seaborn-whitegrid: риск несовместимости. Нет MAX сети в проверенном модуле. MPL требует соблюдения условий при распространении изменённых файлов. Commit develop старый, pushed_at 2024-08-01.

## salesforce/Merlion

- Ревизия: [39507642dc3d](https://github.com/salesforce/Merlion/commit/39507642dc3d7b8d04232e34e9f36b372cf4912d); дата коммита: 2026-03-11; версия: commit.
- Лицензия: BSD-3-Clause. Не юридическое заключение.
- Просмотренные файлы: [merlion/dashboard/models/anomaly.py](https://github.com/salesforce/Merlion/blob/39507642dc3d7b8d04232e34e9f36b372cf4912d/merlion/dashboard/models/anomaly.py).
- Зависимости: Merlion ModelFactory, TSADMetric, Plotly (полное дерево не проверено).
- Тесты/CI: CI/tests; открытые элементы: 39. [Issues](https://github.com/salesforce/Merlion/issues).
- Решение: **Исключить из основы**.
- Вывод (структура, совместимость, сеть и риски): Репозиторий архивирован; список алгоритмов содержит adjacent literals LocalOutlierFactor и ETSDetector (вероятная ошибка). Issue #183 feature request. Высокая цена сопровождения; не применять как производственный alarm engine.

## max-messenger/max-front-app

- Ревизия: [93c6c707fc97](https://github.com/max-messenger/max-front-app/commit/93c6c707fc97a846e75988bd4094171ad0816984); дата коммита: 2026-11-26; версия: 0.0.0 (root).
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [package.json](https://github.com/max-messenger/max-front-app/blob/93c6c707fc97a846e75988bd4094171ad0816984/package.json), [cli/src/post-process/dependencies.ts](https://github.com/max-messenger/max-front-app/blob/93c6c707fc97a846e75988bd4094171ad0816984/cli/src/post-process/dependencies.ts).
- Зависимости: React 19.2.8, Vite, @maxhub/max-ui ^0.9.0, TanStack.
- Тесты/CI: CLI test templates; открытые элементы: 0. [Issues](https://github.com/max-messenger/max-front-app/issues).
- Решение: **Использовать позже как шаблон**.
- Вывод (структура, совместимость, сеть и риски): npm install выполняется генератором, есть dry-run; не запускать без lockfile/аудита. Внешняя сеть npm и MAX Bridge при развёртывании. Не реализован в Stage 00.

## max-messenger/max-ui

- Ревизия: [bd1af6f990f3](https://github.com/max-messenger/max-ui/commit/bd1af6f990f3af2f1de10812dcce85f090d326d0); дата коммита: 2026-11-11; версия: 0.9.2.
- Лицензия: MIT (package.json). Не юридическое заключение.
- Просмотренные файлы: [package.json](https://github.com/max-messenger/max-ui/blob/bd1af6f990f3af2f1de10812dcce85f090d326d0/package.json), [src/index.ts](https://github.com/max-messenger/max-ui/blob/bd1af6f990f3af2f1de10812dcce85f090d326d0/src/index.ts).
- Зависимости: React/TS, Radix, Storybook.
- Тесты/CI: Storybook CI; открытые элементы: 21. [Issues](https://github.com/max-messenger/max-ui/issues).
- Решение: **Использовать позже как зависимость**.
- Вывод (структура, совместимость, сеть и риски): Экспорт компонентов и hooks; issues #310, #309, #308 UI. Нет LICENSE в дереве; подтверждать условия npm-пакета до распространения. Сетевые зависимости целиком не проверены.

## just-trust-digital/max-chat-archive

- Ревизия: [31dd26b3f120](https://github.com/just-trust-digital/max-chat-archive/commit/31dd26b3f12080b23c58f041dbf7ac6e68d2d3cf); дата коммита: 2026-11-05; версия: 0.3.21-dev.20261105.2.
- Лицензия: MaxExport No-Sale 1.0. Не юридическое заключение.
- Просмотренные файлы: [manifest.json](https://github.com/just-trust-digital/max-chat-archive/blob/31dd26b3f12080b23c58f041dbf7ac6e68d2d3cf/manifest.json), [LICENSE](https://github.com/just-trust-digital/max-chat-archive/blob/31dd26b3f12080b23c58f041dbf7ac6e68d2d3cf/LICENSE).
- Зависимости: Chromium MV3, content scripts.
- Тесты/CI: CI/release; открытые элементы: 1. [Issues](https://github.com/just-trust-digital/max-chat-archive/issues).
- Решение: **Исключить**.
- Вывод (структура, совместимость, сеть и риски): Не официальный Bot API: работает в web.max.ru. Host permissions включая GitHub и pult.justtrust.digital/bugs/report. Наличие permission не доказывает передачу данных; требуется отдельный аудит. Issue #1 замедление >2000 сообщений. Internal use допускается, продажа ограничена.

## RuslanStrogov/awesome-max-integrations

- Ревизия: [785c574de8bd](https://github.com/RuslanStrogov/awesome-max-integrations/commit/785c574de8bda8c45d6257a7214fba9e8dc6a10d); дата коммита: 2026-10-27; версия: commit.
- Лицензия: MIT. Не юридическое заключение.
- Просмотренные файлы: [README.md](https://github.com/RuslanStrogov/awesome-max-integrations/blob/785c574de8bda8c45d6257a7214fba9e8dc6a10d/README.md).
- Зависимости: Каталог; нет исполняемого кода.
- Тесты/CI: Нет; открытые элементы: 0. [Issues](https://github.com/RuslanStrogov/awesome-max-integrations/issues).
- Решение: **Справочник**.
- Вывод (структура, совместимость, сеть и риски): Два файла в дереве; ссылки на официальные и неофициальные проекты. Не запускать инструкции; каждый кандидат проверять отдельно.

## Контроль перед включением зависимостей

1. Клонировать закреплённые commit, сверить дерево и лицензии; не исполнять install hooks.
2. Выполнить локально проверку SBOM, OSV/pip-audit/npm audit (без корпоративного кода/данных), ручной анализ сетевых путей и тестов.
3. Проверить TLS CA Минцифры через утверждённое хранилище, запретить отключение TLS, редиректы с токеном и неразрешённый egress.
4. Закрепить версии, хеши и контейнерные digest; провести тесты на Windows и Linux. Утвердить лицензии моделей отдельно.
5. Для MAX проверить права, контракт API, доступ к истории и границы from/to на отдельном тестовом чате; не выводить токен в логи.
