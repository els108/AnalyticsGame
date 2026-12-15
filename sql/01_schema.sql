PRAGMA foreign_keys = ON;  -- Включаем проверку ссылок между таблицами для текущего подключения к SQLite.
CREATE TABLE dim_users (  -- Создаём таблицу игроков. Одна строка соответствует одному игроку.
 user_id INTEGER PRIMARY KEY, registered_at TEXT NOT NULL,  -- Уникальный числовой ID игрока и обязательное время регистрации.
 platform TEXT NOT NULL CHECK(platform IN ('pc','ps','xbox','mobile')),  -- Платформа обязательна. CHECK разрешает только четыре указанных значения.
 country TEXT NOT NULL, install_source TEXT NOT NULL,  -- Страна игрока и источник установки игры обязательны.
 campaign_id TEXT, is_bot INTEGER NOT NULL CHECK(is_bot IN (0,1)),  -- Кампания может отсутствовать. Флаг бота принимает 0 или 1.
 is_test INTEGER NOT NULL CHECK(is_test IN (0,1))  -- Флаг тестового аккаунта принимает 0 или 1.
);  -- Заканчиваем описание таблицы игроков.
CREATE TABLE fact_sessions (  -- Создаём таблицу сессий. Одна строка соответствует одному заходу в игру.
 session_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES dim_users,  -- Задаём ID сессии и ссылку на существующего игрока из dim_users.
 started_at TEXT NOT NULL, ended_at TEXT,  -- Начало сессии обязательно. Конец может пока отсутствовать.
 platform TEXT NOT NULL, app_version TEXT NOT NULL,  -- Записываем платформу и версию приложения для этого захода.
 CHECK(ended_at IS NULL OR ended_at >= started_at)  -- Если конец указан, он должен совпадать с началом или быть позже.
);  -- Заканчиваем описание таблицы сессий.
CREATE TABLE fact_events (  -- Создаём таблицу событий. Одна строка соответствует одному событию.
 event_id TEXT PRIMARY KEY, event_ts TEXT NOT NULL,  -- Задаём ID события и обязательное время, когда оно произошло.
 user_id INTEGER NOT NULL REFERENCES dim_users,  -- Указываем существующего игрока, связанного с событием.
 session_id TEXT NOT NULL REFERENCES fact_sessions,  -- Указываем существующую сессию, в которой произошло событие.
 event_name TEXT NOT NULL, app_version TEXT NOT NULL,  -- Записываем тип события и версию приложения.
 platform TEXT NOT NULL, props TEXT NOT NULL CHECK(json_valid(props))  -- Храним платформу и дополнительные данные, например координаты. SQLite проверяет формат JSON.
);  -- Заканчиваем описание таблицы событий.
CREATE TABLE fact_matches (  -- Создаём таблицу матчей. Одна строка описывает матч целиком.
 match_id TEXT PRIMARY KEY, mode TEXT NOT NULL, map TEXT NOT NULL,  -- Записываем ID матча, игровой режим и карту.
 region TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT NOT NULL,  -- Регион, начало и конец матча обязательны.
 CHECK(ended_at >= started_at)  -- Проверяем, что матч закончился не раньше своего начала.
);  -- Заканчиваем описание таблицы матчей.
CREATE TABLE fact_match_players (  -- Создаём таблицу участия игроков. Одна строка описывает одного игрока в одном матче.
 match_id TEXT NOT NULL REFERENCES fact_matches,  -- Ссылаемся на существующий матч из fact_matches.
 user_id INTEGER NOT NULL REFERENCES dim_users,  -- Ссылаемся на существующего игрока из dim_users.
 match_started_at TEXT NOT NULL, mode TEXT NOT NULL,  -- Сохраняем время начала и режим матча вместе с результатом участия.
 kills INTEGER NOT NULL, deaths INTEGER NOT NULL, assists INTEGER NOT NULL,  -- Храним число убийств, смертей и результативных помощей игрока.
 damage INTEGER NOT NULL, is_win INTEGER NOT NULL,  -- Записываем урон и флаг победы. В данных 1 означает победу, 0 — её отсутствие.
 queue_time_sec INTEGER NOT NULL, left_early INTEGER NOT NULL,  -- Записываем ожидание матча в секундах и флаг досрочного выхода.
 skill_rating INTEGER NOT NULL, PRIMARY KEY(match_id,user_id)  -- Храним рейтинг. Ключ из двух столбцов запрещает повторять пару «матч и игрок».
);  -- Заканчиваем описание таблицы участников.
CREATE TABLE fact_payments (  -- Создаём таблицу покупок. Одна строка соответствует одному платежу.
 payment_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES dim_users,  -- Задаём ID платежа и ссылку на существующего игрока, который его сделал.
 paid_at TEXT NOT NULL, amount_usd DECIMAL(12,2) NOT NULL CHECK(amount_usd>=0),  -- Храним время и сумму в долларах. Отрицательная сумма запрещена.
 product_id TEXT NOT NULL, is_refunded INTEGER NOT NULL CHECK(is_refunded IN (0,1)),  -- Задаём товар и флаг возврата. Флаг принимает 0 или 1.
 refunded_at TEXT, CHECK((is_refunded=0 AND refunded_at IS NULL) OR  -- Поле для даты возврата. При отсутствии возврата дата должна быть пустой.
 (is_refunded=1 AND refunded_at >= paid_at))  -- Если возврат отмечен и дата указана, она должна быть не раньше покупки.
);  -- Заканчиваем описание таблицы платежей.
CREATE TABLE dim_calendar (dt TEXT PRIMARY KEY);  -- Создаём календарь. Одна строка соответствует одной дате, даже если в этот день никто не играл.
CREATE TABLE agg_user_daily (  -- Создаём дневную витрину. В неё будут записываться итоги по каждому активному игроку за день.
 dt TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES dim_users,  -- В каждой строке указываем дату итога и существующего игрока.
 sessions_cnt INTEGER NOT NULL, playtime_sec INTEGER NOT NULL,  -- Сохраняем число начавшихся сессий и их суммарную длительность в секундах.
 matches_cnt INTEGER NOT NULL, kills INTEGER NOT NULL, deaths INTEGER NOT NULL,  -- Сохраняем число участий в матчах, убийств и смертей игрока за день.
 wins INTEGER NOT NULL, revenue_usd DECIMAL(12,2) NOT NULL,  -- Сохраняем число побед и выручку игрока за день.
 PRIMARY KEY(dt,user_id)  -- Пара «дата и игрок» уникальна. Несколько заходов в один день дают одну итоговую строку.
);  -- Заканчиваем описание дневной витрины.
CREATE INDEX ix_sessions_user_time ON fact_sessions(user_id,started_at);  -- Индекс ускоряет поиск сессий конкретного игрока по времени начала.
CREATE INDEX ix_payments_user_time ON fact_payments(user_id,paid_at);  -- Индекс ускоряет поиск платежей конкретного игрока по времени покупки.
CREATE INDEX ix_daily_user_date ON agg_user_daily(user_id,dt);  -- Индекс ускоряет поиск активных дней конкретного игрока.
