-- Запускаем в SQLite для готовой базы data/shooter_8gb.sqlite. Запросы читают данные.
PRAGMA page_size;  -- Показываем размер одной страницы SQLite в байтах.
PRAGMA page_count;  -- Показываем общее число страниц. Умножив его на размер страницы, получим размер основного файла базы.
PRAGMA freelist_count;  -- Показываем число свободных страниц. Для занятых страниц вычитаем это число из общего.
PRAGMA quick_check;  -- Выполняем быструю проверку структуры SQLite. При успехе результат — ok.
PRAGMA foreign_key_check;  -- Ищем нарушенные ссылки между таблицами. При успехе список нарушений пуст.

SELECT 'dim_users' table_name,count(*) rows FROM dim_users  -- Считаем регистрации и задаём названия колонок результата — название таблицы и количество строк.
UNION ALL SELECT 'fact_sessions',count(*) FROM fact_sessions  -- UNION ALL добавляет под предыдущей строкой количество сессий.
UNION ALL SELECT 'fact_events',count(*) FROM fact_events  -- Добавляем количество событий телеметрии.
UNION ALL SELECT 'fact_matches',count(*) FROM fact_matches  -- Добавляем количество матчей.
UNION ALL SELECT 'fact_match_players',count(*) FROM fact_match_players  -- Добавляем количество участий игроков. У одного матча может быть несколько строк участия.
UNION ALL SELECT 'fact_payments',count(*) FROM fact_payments  -- Добавляем количество платежей.
UNION ALL SELECT 'agg_user_daily',count(*) FROM agg_user_daily  -- Добавляем количество строк дневной витрины, то есть пар «активный день и игрок».
UNION ALL SELECT 'dim_calendar',count(*) FROM dim_calendar;  -- Добавляем число дат календаря. Итого запрос показывает счётчики восьми таблиц.

SELECT min(started_at) first_session,max(ended_at) last_session FROM fact_sessions;  -- Смотрим самое раннее начало сессии и самое позднее заполненное время её окончания.
SELECT event_name,count(*) events FROM fact_events GROUP BY event_name;  -- Считаем количество событий каждого типа.
SELECT event_id,event_ts,user_id,session_id,event_name,props FROM fact_events LIMIT 10;  -- Показываем до десяти примеров событий с параметрами. Порядок выборки не задан.

-- Следующий запрос ищет матчи с нарушениями. Если нарушений нет, результат пуст.
SELECT match_id,count(*) players,sum(is_win) winners,sum(kills)-sum(deaths) balance  -- Для матча считаем участников, победителей и разницу между общим числом убийств и смертей.
FROM fact_match_players GROUP BY match_id  -- Объединяем строки участников в группы по ID матча.
HAVING count(*)<>10 OR sum(is_win)<>5 OR sum(kills)<>sum(deaths);  -- Оставляем группы, где участников не 10, победителей не 5 или суммы убийств и смертей различаются.
