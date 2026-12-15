WITH base AS (  -- Готовим исходные суммы и количество игроков для каждого дня.
 SELECT c.dt,count(a.user_id) dau,coalesce(sum(a.sessions_cnt),0) sessions,  -- Берём дату из календаря. Считаем активных игроков (DAU) и суммируем их сессии.
 coalesce(sum(a.playtime_sec),0) playtime_sec,  -- Суммируем время всех активных игроков за день в секундах. Когда записей нет, ставим 0.
 coalesce(sum(a.matches_cnt),0) matches,  -- Суммируем участия в матчах за день. Когда участий нет, ставим 0.
 coalesce(sum(a.revenue_usd),0) revenue,  -- Суммируем дневную выручку из витрины. Когда её нет, ставим 0.
 sum(CASE WHEN a.revenue_usd>0 THEN 1 ELSE 0 END) payers,  -- Считаем игроков с положительной выручкой после учтённых возвратов в этот день.
 sum(CASE WHEN date(u.registered_at)=c.dt THEN 1 ELSE 0 END) new_active_users,  -- Считаем активных игроков, которые зарегистрировались в этот же день.
 (SELECT count(*) FROM dim_users n WHERE NOT n.is_bot AND NOT n.is_test  -- Отдельно считаем все регистрации. Исключаем ботов и тестовые аккаунты.
 AND date(n.registered_at)=c.dt) new_users,  -- Берём регистрации на дату календаря, в том числе регистрации без игрового захода.
 (SELECT count(DISTINCT user_id) FROM agg_user_daily w  -- Для WAU считаем уникальных игроков по всем дням окна, даже если один игрок заходил много раз.
 WHERE w.dt BETWEEN date(c.dt,'-6 days') AND c.dt) wau,  -- Окно WAU — текущий день и шесть предыдущих дней включительно.
 (SELECT count(DISTINCT user_id) FROM agg_user_daily m  -- Для MAU также считаем уникальных игроков во всём окне.
 WHERE m.dt BETWEEN date(c.dt,'-29 days') AND c.dt) mau  -- Окно MAU — текущий день и двадцать девять предыдущих дней включительно.
 FROM dim_calendar c LEFT JOIN agg_user_daily a USING(dt)  -- Берём даты из календаря. LEFT JOIN сохраняет даже дни без активных игроков.
 LEFT JOIN dim_users u USING(user_id)  -- Присоединяем карточку игрока, чтобы узнать дату регистрации.
 WHERE c.dt < date(:cutoff) GROUP BY c.dt  -- Оставляем дни до границы среза и выдаём один итог на дату.
), ratios AS (  -- На основе дневных сумм рассчитываем доли и средние.
 SELECT *,dau-new_active_users returning_users,  -- Вернувшиеся — все активные минус активные, зарегистрировавшиеся в тот же день.
 1.0*dau/nullif(mau,0) stickiness,  -- Stickiness — доля месячной аудитории, активная за день. NULLIF заменяет нулевой знаменатель на NULL.
 1.0*sessions/nullif(dau,0) sessions_per_dau,  -- Частота заходов — число сессий, делённое на DAU. Число 1.0 даёт дробный результат.
 1.0*playtime_sec/nullif(sessions,0) avg_session_length_sec,  -- Средняя длительность захода — суммарные секунды, делённые на число сессий.
 1.0*playtime_sec/nullif(dau,0) playtime_per_dau_sec,  -- Время на активного игрока — суммарные секунды, делённые на DAU.
 1.0*matches/nullif(dau,0) matches_per_dau,  -- Матчи на активного игрока — число участий в матчах, делённое на DAU.
 1.0*payers/nullif(dau,0) paying_share,  -- Доля платящих — число плательщиков, делённое на DAU.
 1.0*revenue/nullif(dau,0) arpdau,  -- ARPDAU — выручка на одного активного игрока, включая неплатящих.
 1.0*revenue/nullif(payers,0) arppu FROM base  -- ARPPU — выручка на одного плательщика. Если плательщиков нет, возвращаем NULL.
)  -- Заканчиваем расчёт долей и средних.
SELECT *,avg(stickiness) OVER(ORDER BY dt ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)  -- Считаем средний Stickiness за текущий и шесть предыдущих дней. AVG пропускает NULL.
 stickiness_ma7 FROM ratios ORDER BY dt;  -- Даём скользящему среднему имя stickiness_ma7 и сортируем итог по дате.
