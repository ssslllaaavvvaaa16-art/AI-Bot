# Сверка требований Release 1.0

Проверка артефактов и кода по speckit-analyze и speckit-converge. Официальный PowerShell check-prerequisites принял spec, plan и tasks всех восьми блоков. Результаты тестов в TEST_RESULTS.md.

| Блок | Доказательство | Остаток |
|---|---|---|
| F01 | test_auth_permissions_and_scope, test_retry_recovery_and_subscription | Сверка актуального поведения настоящего MAX и TLS |
| F02 | test_full_path_and_unchanged_text, test_webhook_and_browser_boundaries | HTTPS ingress и задержки реальной платформы |
| F03 | test_cursor_rollback_dedup_edit_delete_and_backup, test_history_boundaries_and_same_millisecond | Недоступные сообщения и правки во время сбоя |
| F04 | test_archive_formats_and_end_exclusion | Пробный корпоративный формат после согласования |
| F05 | test_smtp_uncertain_prevents_automatic_duplicate, test_smtp_retryable_before_data_and_crash_claim | Реальная доставка через согласованный SMTP |
| F06 | test_schedule_and_single_instance, preview задания Windows | Регистрация и тест после входа пользователя |
| F07 | test_webhook_and_browser_boundaries, открытие истории из копии демонстрации | Работа пользователей в пилоте |
| F08 | 30 тестов и сценарий RC в PowerShell | 14-дневная приёмка |

Основные различия пилота и демо отражены в BLOCKERS.md. Операционные задачи, требующие внешнего доступа, остаются открытыми.
