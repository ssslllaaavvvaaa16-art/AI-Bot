"""Explicit, read-only diagnostics and local EML preview for pilot setup."""
from datetime import datetime, timezone
from html import escape
import json
import re

from .collector import normalize_message
from .delivery import make_archive, make_mail
from .journal import connect, now_ms
from .max_api import MaxError, SECRET
from .release import atomic_write, due_day, window
from .secret_store import save_secret, secret_path

STEPS = (
    ("register", "Регистрация бота MAX", "Создайте тестового бота на business.max.ru. Затем сохраните токен."),
    ("token", "Ввод API-токена", "Вставьте токен. Для замены введите новое значение. Хранилище привязано к пользователю Windows."),
    ("identity", "Проверка токена", "Разрешите запрос /me. При 401 обновите токен, при ошибке TLS проверьте доверенный сертификат."),
    ("info", "Информация о боте", "Сверьте имя и ID из проверки токена с карточкой бота."),
    ("group", "Добавление бота в группу", "В интерфейсе MAX добавьте бота в согласованную группу и назначьте администратором с правом читать все сообщения."),
    ("rights", "Проверка прав", "Укажите ID группы в настройках. При 403 проверьте членство, роль и право read_all_messages."),
    ("sources", "Разрешённые чаты", "Сохраните ID и названия в настройках. В TEST допускается только одна группа."),
    ("messages", "Проверка сообщений", "Добавьте контрольную реплику в тестовую группу. Проверка истории смотрит последние 24 часа без продвижения курсора."),
    ("address", "Электронная почта", "Сохраните согласованные адреса отправителя и получателя. В TEST допускается один получатель."),
    ("smtp", "Настройка SMTP", "Укажите сервер, порт и TLS в настройках. Сохраните пароль при необходимости, затем запустите проверку подключения."),
    ("eml", "Тестовый EML", "Сформируйте локальный файл из синтетических данных и проверьте адресата и вложения."),
    ("schedule", "Расписание", "Проверьте часовой пояс, границу суток и ближайшее время отчёта. Измените их в настройках при необходимости."),
    ("autostart", "Автозапуск", "Просмотрите Install-Autostart.ps1. После согласования зарегистрируйте задачу под текущим пользователем."),
    ("ready", "Готовность", "Повторите шаги, которые требуют внимания. Проверьте согласование запуска и отдельное разрешение SMTP."),
)

def key(config):
    import hashlib
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def readiness(app):
    config = app.load()
    with connect(app.journal.path) as db:
        row = db.execute("SELECT value FROM runtime WHERE key='setup_checks'").fetchone()
    checks = json.loads(row[0]) if row else {}
    if checks.get("settings") != key(config):
        checks = {}
    token_saved = app.profile == "DEMO" or secret_path(app.root, "MAX_TOKEN").is_file() or bool(app.secret("MAX_TOKEN"))
    local = {
        "token": token_saved,
        "sources": bool(config["sources"]),
        "address": all(not value.endswith(".invalid") for value in [config["sender"], *config["recipients"]]),
        "schedule": True,
    }
    states = {name: checks.get(name) for name, _, _ in STEPS}
    for item, value in local.items():
        states[item] = "Готово" if value else None
    states["info"] = checks.get("identity")
    states["register"] = "Токен проверен" if checks.get("identity") else None
    states["group"] = "Членство и права подтверждены" if checks.get("rights") else None
    applied = config == app.config
    ready = all(states[item] for item in ("identity", "rights", "sources", "messages", "address", "smtp", "eml")) and applied
    states["ready"] = "Проверки пройдены. Автозапуск проверяется отдельно." if ready else "Требуются проверки или перезапуск"
    return states, checks


def wizard_page(app, form):
    states, _ = readiness(app)
    buttons = {"identity": "Проверить токен", "rights": "Проверить права",
               "messages": "Проверить историю", "smtp": "Проверить SMTP", "eml": "Создать EML",
               "autostart": "Проверить задачу Windows"}
    rows = []
    for number, (name, title, instruction) in enumerate(STEPS, 1):
        controls = ""
        if name in buttons:
            controls += form(app.csrf, "setup/" + name, buttons[name])
        if name == "eml" and (app.root / "setup-preview.eml").is_file():
            controls += '<a href="/setup-preview.eml" download>Скачать EML</a>'
        if app.profile != "DEMO" and name in ("token", "smtp"):
            label = "Токен MAX" if name == "token" else "Пароль SMTP"
            controls += form(app.csrf, "setup/" + name + "-secret", "Сохранить",
                             f'<label>{label} <input name="secret" type="password" '
                             'autocomplete="new-password" maxlength="2048" required></label>')
        state = states[name] or "Ожидает настройки"
        rows.append(f"<li><h3>{number}. {title}</h3><p><strong>{escape(state)}</strong></p>"
                    f"<p>{instruction}</p>{controls}</li>")
    return (f'<section id="setup"><h2>Первоначальная настройка · {app.profile}</h2>'
            '<p>Для смены профиля остановите приложение и выберите профиль при запуске. '
            '<a href="#system">Открыть настройки</a></p><ol>' + "".join(rows) + "</ol></section>")


def action(app, name, fields):
    with app.job_lock:
        config = app.load()
        _, previous = readiness(app)
        checks = {"settings": key(config), **previous}
        if name in ("token-secret", "smtp-secret"):
            if app.profile == "DEMO":
                raise ValueError("Для ввода секретов откройте отдельный профиль TEST или PRODUCTION")
            kind = "MAX_TOKEN" if name == "token-secret" else "SMTP_PASSWORD"
            value = fields["secret"][0]
            if kind == "MAX_TOKEN" and not re.fullmatch(r"[!-~]{1,2048}", value):
                raise ValueError("Некорректный формат токена")
            save_secret(app.root, kind, value)
            for item in (("identity", "rights", "messages") if kind == "MAX_TOKEN" else ("smtp",)):
                checks.pop(item, None)
            app.journal.set_runtime("setup_checks", checks)
            return "Секрет сохранён. Запустите проверку."
        checks.pop(name, None)
        if name == "identity":
            checks.pop("rights", None)
            checks.pop("messages", None)
        if name == "rights":
            checks.pop("messages", None)
        app.journal.set_runtime("setup_checks", checks)
        if name in ("identity", "rights", "messages"):
            api = app.api(config, probe=True)
            identity = api.identity()
            checks["identity"] = f"{identity['name'] or 'Бот'} · ID {identity['user_id']}"
            if name != "identity":
                if not api.chat_ids:
                    raise ValueError("Сохраните ID разрешённой группы")
                for chat in api.chat_ids:
                    api.check_chat(chat, identity["user_id"])
                    if name == "messages":
                        end = now_ms() + 1
                        history = api.history_page(chat, end - 86400000, end, count=10)
                        if not any(normalize_message(entry, {chat}) for entry in history):
                            raise MaxError("MAX_TEST_MESSAGE_NOT_FOUND")
                checks["rights"] = f"Права проверены для {len(api.chat_ids)} групп"
            if name == "messages":
                checks[name] = "В разрешённых группах получены сообщения"
        elif name == "smtp":
            app.provider(config, probe=True).check()
            checks[name] = "SMTP ответил на проверку. Письмо не отправлялось."
        elif name == "eml":
            day = due_day(datetime.now(timezone.utc), config)
            start, end = window(day, config)
            files, manifest = make_archive(app.journal, {}, start, end, [])
            files["wellmonitor-demo.txt"] = "Синтетическая контрольная сводка\nПроверка вложения\n".encode()
            wire = make_mail("setup-preview", day, config["sender"], config["recipients"],
                             "Тест WellMonitor", files, manifest, ["txt"], 100000)
            atomic_write(app.root / "setup-preview.eml", wire)
            checks[name] = "Файл setup-preview.eml создан в каталоге профиля"
        elif name == "autostart":
            import os
            import subprocess
            if os.name != "nt" or app.profile == "DEMO":
                checks[name] = "Автозапуск доступен для TEST и PRODUCTION на Windows"
            else:
                try:
                    status = subprocess.run(["schtasks.exe", "/Query", "/TN", f"WellMonitor Bot {app.profile}"],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
                except subprocess.TimeoutExpired:
                    raise RuntimeError("Проверка задачи Windows не завершилась") from None
                checks[name] = ("Задача найдена" if status.returncode == 0
                                else "Задача не найдена или недоступна текущему пользователю")
        else:
            raise ValueError("Неизвестный шаг")
        app.journal.set_runtime("setup_checks", checks)
        return checks[name]
