-- Для сравнения когорт заканчиваем окно наблюдения на D30 у каждой из них.
WITH horizons(n) AS (VALUES(1),(3),(7),(14),(30))  -- Задаём пять вариантов начала окна — D1, D3, D7, D14 и D30.
SELECT date(u.registered_at) cohort,h.n,  -- Выводим дату регистрации когорты и выбранный день начала окна.
 1.0-count(DISTINCT a.user_id)*1.0/count(DISTINCT u.user_id) churn  -- Churn — 1 минус доля игроков, активных хотя бы раз в окне. DISTINCT считает каждого один раз.
FROM dim_users u CROSS JOIN horizons h  -- Для каждого зарегистрированного игрока рассматриваем все пять вариантов начала окна.
LEFT JOIN agg_user_daily a ON a.user_id=u.user_id  -- Присоединяем дни активности по ID игрока. LEFT JOIN сохраняет в знаменателе и тех, у кого визитов нет.
 AND a.dt BETWEEN date(u.registered_at,'+'||h.n||' days') AND date(u.registered_at,'+30 days')  -- Ищем визиты с Dn по D30 включительно. При n=30 проверяется только D30.
WHERE NOT u.is_bot AND NOT u.is_test  -- Исключаем ботов и тестовые аккаунты.
 AND date(u.registered_at,'+30 days')<date(:cutoff)  -- Оставляем только когорты, у которых D30 уже наблюдался до границы среза.
GROUP BY 1,2 ORDER BY 1,2;  -- Группируем и сортируем по дате регистрации и стартовому дню окна.
