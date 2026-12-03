# WellMonitor Bot · Release 1.0 RC

Приложение на Python 3.11+ собирает сообщения из групп MAX в SQLite и формирует сводки для отправки по электронной почте. Для сборщика, отчётов и почты достаточно стандартной библиотеки Python.

## Запуск тестового сценария на Windows

Откройте PowerShell 7 в каталоге проекта.

```powershell
pwsh -NoProfile -File .\scripts\start-release.ps1 -Data .\output-rc -Command demo
pwsh -NoProfile -File .\scripts\start-release.ps1 -Data .\output-rc\demo-rc-ui -Command web
```

Откройте http://127.0.0.1:18767. В истории видна отправка через Mock SMTP. Пять TXT, report.eml и манифест лежат в `output-rc\demo-rc`. Сценарий сам поднимает локальные заглушки на временных портах.

## Управление

```powershell
python -m wellmonitor_bot.release --data output-release init
python -m wellmonitor_bot.release --data output-release web
python -m wellmonitor_bot.release --data output-release report 2026-12-03
python -m wellmonitor_bot.release --data output-release backup
python -m wellmonitor_bot.release --data output-release status
```

Консоль на localhost. Измените источники, отчётное окно, расписание, форматы и почту в разделе «Система → Настройки», затем перезапустите процесс. `run` запускает сборщик и консоль. `collect ДАТА` запрашивает доступную историю окна, `report ДАТА` создаёт EML, `deliver ДАТА` выполняет разрешённую доставку согласно настройке. Команды `check-max` и `check-mail` проверяют подключения. Пока процесс `run` удерживает каталог, используйте панель или остановите процесс перед ручной операцией. Дата — день окончания отчётного окна. По умолчанию граница 02:00, отправка в 07:00, Asia/Yekaterinburg и пять UTF-8 TXT.

`backup.sqlite` и `backup-auto.sqlite` — снимки SQLite. Для восстановления остановите приложение и поместите проверенную копию под именем `wellmonitor.sqlite` в отдельный каталог данных с соответствующим `settings.json`. Отчёты и EML копируются отдельно. Импортируйте CSV как текст, если открываете переписку в табличном редакторе.

## Пилот MAX после согласования

1. Создайте чат-бота в разделе «Чат-боты» на [платформе MAX для партнёров](https://business.max.ru/). Пройдите проверку, если платформа её требует. Скопируйте токен в настройках бота. См. [подключение через API](https://dev.max.ru/docs/chatbots/bots-coding/prepare/).
2. Добавьте бота в согласованные тестовые группы. Назначьте администратором с правом `read_all_messages` и получите их ID по [инструкции MAX](https://dev.max.ru/docs-api/methods/GET/chats). Введите ID и имена источников в интерфейсе. `mock_max` оставьте пустым. Для тестов выберите polling, для постоянной эксплуатации — webhook. Используйте отдельный каталог `output-pilot`.
3. Установите согласованный корневой сертификат в системное доверенное хранилище или передайте проверенный PEM через `WMB_MAX_CA_FILE`. Платформа использует [platform-api2.max.ru](https://dev.max.ru/docs-api/).
4. Сохраните токен через `pwsh -File .\scripts\set-release-secret.ps1 -Data .\output-pilot -Kind MAX_TOKEN`. Запустите проверку `pwsh -File .\scripts\start-release.ps1 -Data .\output-pilot -EnableMax -Command check-max`. DPAPI привязывает секрет к пользователю Windows и этому компьютеру.
5. Для webhook сохраните отдельный секрет `WEBHOOK_SECRET` (5–256 символов из букв ASCII, цифр, подчёркивания и дефиса). Согласованный HTTPS reverse proxy на 443 должен направлять только POST `/max/webhook` к `127.0.0.1:18767` и передавать `X-Max-Bot-Api-Secret`. После согласования зарегистрируйте подписку в остановленном приложении. Команды приведены ниже. Правила доставки указаны в [POST /subscriptions](https://dev.max.ru/docs-api/methods/POST/subscriptions).

```powershell
.\scripts\start-release.ps1 -Data .\output-pilot -EnableMax -Command subscribe -CommandArgs @('https://СОГЛАСОВАННЫЙ-ХОСТ/max/webhook','--approve')
pwsh -File .\scripts\start-release.ps1 -Data .\output-pilot -EnableMax -Command run
```

Если на боте есть подписка, Long Polling остановится. Управляйте подпиской через согласованного администратора. Штатный сервис должен оставаться доступен в пределах окна повторной доставки MAX.

## Почта и автозапуск после согласования

В панели задайте согласованный SMTP-сервер, порт, `starttls` или `implicit`, отправителя, получателей и имя пользователя. Начните с `DRY_RUN` и проверьте содержимое EML. Для SMTP-пароля используйте скрипт DPAPI с видом `SMTP_PASSWORD`. После согласования переключите режим на `LIVE`, запустите `check-mail` с `-EnableSmtp`, затем выполните согласованную тестовую отправку через `deliver` с датой тестового отчёта. Для регулярной работы запускайте с `-EnableMax -EnableSmtp`.

`RETRYABLE` допускает до трёх попыток с паузой. `SENT` означает подтверждение SMTP-сервером. `UNKNOWN` и оставшийся после аварии `SENDING` требуют сверки по Message-ID с почтовым администратором. Эти статусы блокируют автоматическую повторную отправку. Поздние изменения после закрытия отправленного отчёта требуют согласования процедуры корректировки.

```powershell
pwsh -File .\scripts\install-release-task.ps1 -Data .\output-pilot -EnableMax -EnableSmtp
```

Команда выводит параметры. После разрешения добавьте `-Register`. Задание запускается при входе согласованного пользователя Windows, с повторным запуском при ошибке и ограничением одного экземпляра. Для работы до входа пользователя нужен отдельный согласованный контур выполнения.

## Разработка

`python -m unittest discover -s tests -v` запускает синтетические и loopback-тесты. `python -m wellmonitor_bot` запускает прежнее демо Stage 00. Spec Kit v1.4.7 установлен в отдельном окружении на D. Конституция — в `.specify/memory/constitution.md`, требования F01–F08 — в `specs/`. Активный блок можно переключить через `SPECIFY_FEATURE_DIRECTORY`. См. [MASTER_PLAN.md](MASTER_PLAN.md), [BLOCKERS.md](BLOCKERS.md) и [PILOT.md](PILOT.md).

## Подготовка пилота · Stage 08

Для запуска демонстрации используйте `Start-WellMonitor.cmd`, для открытия панели — `Open-Dashboard.cmd`, для проверки — `Check-WellMonitor.cmd`, для остановки — `Stop-WellMonitor.cmd`. Команды используют установленный PowerShell 7. Профиль выбирается явно при запуске. Настройки и данные находятся в `output-pilot` на диске D.

Подключение одной согласованной группы описано в [FIRST_TEST_CHAT.md](FIRST_TEST_CHAT.md). Результаты техаудита и границы текущей приёмки описаны в [AUDIT_STAGE_08.md](AUDIT_STAGE_08.md). Для существующих команд прямого запуска TEST и PRODUCTION укажите соответствующий `-Profile` или `--profile` и их отдельный каталог данных.
