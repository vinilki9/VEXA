# VEXA Wallet 0.3.43 — тестовая интеграция

## Реализовано

- Учётный баланс 0 ₽ создаётся при создании ORM-профиля водителя. Миграция создаёт его для ранее зарегистрированных.
- Финансовые профили: `self_employed`, `sole_proprietor`, `fleet_driver`; смена подтверждённого профиля запрещена без оператора.
- Комиссия VEXA: 10% по умолчанию, в целых копейках.
- Поездки `card` / `sbp`: начисление **только** после завершения поездки **и** достоверно подтверждённой оплаты; порядок событий может быть любым; повторные события не начисляют деньги второй раз.
- Для `cash` / `driver_transfer` комиссия отражается как долг водителя; это НЕ банковские деньги.
- Заявка на выплату: только при активном и проверенном финансовом профиле, положительном доступном остатке, с резервированием суммы, лимитом и идемпотентностью. Выплаты таксопаркам блокированы до отдельной законной интеграции.
- В VEXA Driver: баланс, история, статус проверки, тестовая кнопка вывода и последние заявки.

## Запуск локально, без VPS и реального банка

1. Из папки `backend` установите зависимости `pip install -r requirements.txt`. Для PostgreSQL выполните `alembic upgrade head` на **тестовой копии** БД после резервного копирования. Для чистого SQLite (только локальный одноразовый демо-стенд) используйте `python -m scripts.init_wallet_demo_db`. Историческая цепочка Alembic VEXA содержит миграции ограничений PostgreSQL и не поддерживает полный upgrade на SQLite.
2. В приватном `.env` задайте `ENVIRONMENT=development`, `WALLET_PROVIDER=mock`, `WALLET_COMMISSION_PERCENT=10`, корректный `DATABASE_URL`. Никогда не используйте `mock` в production.
3. В приложении водитель получает `/api/v1/driver/settlement-profile`, выбирает категорию (отдельный API PUT; UI регистрации профиля добавляется позже).
4. Только для теста оператор может подтвердить профиль: `python -m scripts.wallet_demo verify-driver <driver_uuid>` (из `backend`, с корректным `PYTHONPATH`).
5. В Driver создаётся **тестовый** способ вывода. Поездка картой/СБП должна иметь подтверждение тестового платежа: `python -m scripts.wallet_demo confirm-payment <order_uuid> <unique_demo_payment_reference>`.
6. По кнопке «Вывести» создаётся заявка и резервируются деньги. Оператор подтверждает только тестовый результат: `python -m scripts.wallet_demo finish-payout <payout_uuid>` (или `... fail`). Никаких банковских переводов нет.

## API

`GET /api/v1/driver/wallet`; `GET /api/v1/driver/wallet/transactions`;
`GET /api/v1/driver/settlement-profile`; `PUT /api/v1/driver/settlement-profile`;
`GET /api/v1/driver/payout-methods`; `POST /api/v1/driver/payout-methods/mock` (только dev);
`GET /api/v1/driver/payout-requests`; `POST /api/v1/driver/payout-requests`.

Пример запроса на вывод:

```json
{"amount_kopecks":500000,"payout_method_id":"UUID способа","idempotency_key":"random-uuid"}
```

## НЕ готово для реальных денег

Т-Банк/Точка **не подключены**. Нет банковских ключей, webhook-подписей, банковского реестра счетов, договоров, KYC/AML, возвратов, чеков и сверки банка. `WALLET_PROVIDER=disabled` по умолчанию, а тестовый режим блокируется в production. Не начисляйте фактические выплаты по тестовым событиям. Для парка нужен отдельный договор и механизм перечислений надлежащему получателю. Релиз на production запрещён до независимого аудита и банковского sandbox.

## Проверка / ограничения

`python -m pytest -q tests/test_wallet_foundation_0343.py tests/test_driver_status_retry_contract.py` — тесты логики и повторных запросов на SQLite, не заменяет проверку миграций/параллельных операций на PostgreSQL. В этом архиве нет собранных APK/AAB. Android Gradle и банк не проверялись в настоящей среде Android SDK.

Исходный архив — ветка исходников **VEXA 0.3.42 VPS_PRODUCTION_READY**, обновлённая только финансовым модулем до **0.3.43**. Он не синхронизирован автоматически с другим архивом 0.3.42 `LOCAL_NO_OLD_VPS_DRIVER`, файлы `.env`/ключи из этого второго архива намеренно не переносились. Ни GitHub, ни VPS не изменялись.

## Windows / Android Studio

- Android Studio: откройте папку `android/driver`, соберите `app` в конфигурации Debug. Для эмулятора в Gradle указан `http://10.0.2.2`; для физического телефона передайте `-PvexaServerHost=192.168.X.Y -PvexaServerScheme=http` с LAN-адресом вашего ПК.
- Если используется локальный Backend, в `backend/.env` можно взять пример `.env.wallet-local.example`, отредактировать путь к БД и запустить сервер `uvicorn app.main:app --host 0.0.0.0 --port 8000` в локальной сети (только тестовый режим, доступ ограничить файрволом).
- Старый VPS IP удалён из **активных значений по умолчанию** `android/client`, `android/driver`, `backend/config.py` и `.env.example`. Другая историческая документация в архиве могла содержать устаревшие адреса; перед запуском проверяйте свои настройки.
- Для release-сборки требуется явно задать `-PvexaReleaseApiBaseUrl=https://ваш-домен` и `-PvexaReleaseMapBaseUrl=https://ваш-домен/maps`. По умолчанию выпуск блокируется.
