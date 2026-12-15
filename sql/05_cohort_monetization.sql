-- Считаем накопленную выручку и плательщиков для первых 1–30 дней каждой когорты.
WITH RECURSIVE horizons(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM horizons WHERE n<30),  -- Создаём размеры окон от 1 до 30 дней. Окно из n дней включает D0…D(n−1).
users AS MATERIALIZED (  -- Готовим список пользователей для расчёта.
 SELECT user_id,date(registered_at) cohort FROM dim_users  -- Берём ID пользователя и календарную дату регистрации, то есть его когорту.
 WHERE NOT is_bot AND NOT is_test AND registered_at<:cutoff  -- Исключаем ботов, тестовые аккаунты и регистрации на границе среза или позже.
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort),  -- Считаем размер каждой когорты. Включаем и тех, кто ничего не купил.
payments AS MATERIALIZED (  -- Готовим дни с положительной выручкой по каждому игроку.
 SELECT u.user_id,u.cohort,cast(julianday(a.dt)-julianday(u.cohort) AS INTEGER) age,a.revenue_usd  -- Берём ID, когорту, возраст в днях и выручку конкретного игрока за день.
 FROM users u JOIN agg_user_daily a USING(user_id)  -- Соединяем игроков с дневной витриной по ID.
 WHERE a.revenue_usd>0 AND a.dt>=u.cohort AND a.dt<date(u.cohort,'+30 days') AND a.dt<date(:cutoff)  -- Берём положительную выручку с D0 по D29 включительно и только до границы среза.
), revenues AS MATERIALIZED (SELECT cohort,age,sum(revenue_usd) revenue FROM payments GROUP BY cohort,age),  -- Суммируем выручку для каждого дня жизни каждой когорты.
first_payer AS (SELECT user_id,cohort,min(age) age FROM payments GROUP BY user_id,cohort),  -- Находим первый день с положительной выручкой для каждого игрока, чтобы считать его плательщиком один раз.
payers AS MATERIALIZED (SELECT cohort,age,count(*) cnt FROM first_payer GROUP BY cohort,age),  -- Считаем новых плательщиков по когортам и дням их первой учтённой покупки.
totals AS (  -- Готовим накопительные суммы для каждой когорты и длины окна.
 SELECT c.cohort,c.cohort_size,h.n,  -- Берём дату когорты, её размер и длину окна n.
 coalesce((SELECT sum(revenue) FROM revenues r WHERE r.cohort=c.cohort AND r.age<h.n),0) revenue,  -- Суммируем выручку за дни с возрастом меньше n. Для LTV7 это D0–D6.
 coalesce((SELECT sum(cnt) FROM payers p WHERE p.cohort=c.cohort AND p.age<h.n),0) payers  -- Суммируем первых плательщиков за те же дни. Повторные покупки не увеличивают число плательщиков.
 FROM cohorts c CROSS JOIN horizons h  -- Создаём отдельную строку для каждой комбинации когорты и длины окна.
)  -- Заканчиваем подготовку накопительных сумм.
SELECT cohort,cohort_size,n,  -- Выводим дату когорты, её размер и длину окна.
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN revenue END net_revenue,  -- Показываем выручку, если первые n дней полностью наблюдались. Иначе результат NULL.
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN payers END payers,  -- Показываем число уникальных плательщиков только для полного окна.
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*revenue/cohort_size END ltv,  -- LTV — выручка за окно на одного зарегистрированного, включая неплатящих.
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*payers/cohort_size END conversion,  -- Конверсия — доля зарегистрированных, которые стали плательщиками за окно.
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*revenue/nullif(payers,0) END arppu  -- ARPPU — выручка за окно на плательщика. При нуле плательщиков NULLIF возвращает NULL.
FROM totals ORDER BY cohort,n;  -- Сортируем итог по дате когорты и длине окна.
