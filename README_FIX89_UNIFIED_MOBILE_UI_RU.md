# VEXA 0.3.45 — FIX89 Unified Mobile UI

База: VEXA_0.3.45_FIX88_YELLOW_COMPASS_LIVE_LOCATION_MERGED.zip.
Полный архив исходников, не APK. Версия 0.3.45 сохранена.

## Изменения
- Единая палитра Design 2.0 для Client и Driver. Client сгенерирован из design/tokens.json штатным скриптом, без изменений палитры карт.
- Общие карточки, заголовок и декоративная иконка раздела: бирюзовый символ, мягкая подложка и янтарная точка. Поддержка светлой/тёмной темы.
- Client: компактное меню с отдельными страницами существующих настроек. Сохранены обработчики темы, оплаты, геопозиции, сохранённых адресов, авторизации, выхода и истории. Отдельная страница «О приложении» содержит версию и сведения о карте.
- Driver: текущие настройки сохранены, общие карточки и заголовки вместо декоративной надписи VEXA. В рабочих разделах (смена, заказы, деньги, профиль) заголовок соответствует странице. На входе — иконка автомобиля; у пассажира — иконка профиля.
- Общие экраны офлайн-карт и редактора дорог также получили иконки. Технические названия, название приложения, атрибуция карты, тексты соглашений и уведомлений не удалены.
- DriverMap.kt, компас, живые координаты FIX85, дорожный граф, Backend, БД, серверы, веб-панели, Gradle-настройки не изменялись. Размеры спидометра, POI, Zoom не изменялись.

## Проверки
- 10 Kotlin-файлов: синтаксический разбор Kotlin PSI, 0 ошибок. Это не проверка разрешения типов Compose и не сборка APK.
- 6 новых статических тестов FIX89: успешно.
- Старый набор tests: до и после 66 passed, 30 failed, 25 subtests passed. Множества имён неуспешных тестов одинаковы. Старые ошибки не исправлялись в этом UI-патче; тесты не удалялись и не ослаблялись.
- Android SDK в среде отсутствует. Gradle-сборка и визуальная проверка на реальных телефонах не выполнены. Иконки используют Material Icons Extended, уже указанную зависимость.

## Установка
Распаковать в новую папку (не смешивать со старыми ZIP). Открыть VEXA/android/client и VEXA/android/driver по отдельности. Выполнить .\gradlew.bat :app:assembleDebug в каждом проекте. Сохранить свою конфигурацию подключения к серверу и карты. Проверить возврат из всех подразделов, переходы к офлайн-картам, светлую/тёмную тему и маленький экран. Сервер перезапускать не требуется.

## Изменённые исходники
- `android/client/app/src/main/java/ru/vexa/client/PassengerAuthDialog.kt`
- `android/client/app/src/main/java/ru/vexa/client/VexaClientSettingsScreen.kt`
- `android/client/app/src/main/java/ru/vexa/client/VexaDesign.kt`
- `android/driver/app/src/main/java/ru/vexa/driver/DriverSettingsScreen.kt`
- `android/driver/app/src/main/java/ru/vexa/driver/MainActivity.kt`
- `android/shared/vexa-map-offline/src/main/java/ru/vexa/offline/OfflineMapsScreen.kt`
- `android/shared/vexa-map-offline/src/main/java/ru/vexa/offline/RoadStyleEditor68.kt`
- `android/shared/vexa-map-offline/src/main/java/ru/vexa/offline/VexaSectionUi.kt`
- `tests/test_fix89_unified_mobile_ui.py`
