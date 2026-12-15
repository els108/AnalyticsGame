-- Граница среза — полночь UTC после последнего полного дня. Сама граница не включается.
DELETE FROM agg_user_daily;  -- Очищаем старые итоги, чтобы собрать дневную витрину заново.
INSERT INTO agg_user_daily  -- Записываем новые итоговые строки в дневную витрину.
WITH sessions AS (  -- Сначала отдельно готовим итоги по сессиям.
 SELECT date(s.started_at) dt,s.user_id,count(*) sessions_cnt,  -- Берём календарную дату начала, ID игрока и считаем его сессии.
 sum(max(0,cast(round((julianday(min(coalesce(s.ended_at,:cutoff),:cutoff))-  -- Для длительности берём более раннее из конца сессии и границы среза. Если конца нет, берём границу.
 julianday(s.started_at))*86400) AS INTEGER))) playtime_sec  -- Вычитаем начало, переводим дни в секунды и округляем. Отрицательная длительность даёт 0. Затем суммируем.
 FROM fact_sessions s JOIN dim_users u USING(user_id)  -- Присоединяем справочник игроков к сессиям по ID игрока.
 WHERE NOT u.is_bot AND NOT u.is_test AND s.started_at < :cutoff  -- Исключаем ботов, тестовые аккаунты и сессии, начавшиеся на границе среза или позже.
 GROUP BY 1,2  -- GROUP BY 1,2 группирует по первым двум полям результата, дате и игроку.
), matches AS (  -- Отдельно готовим итоги по участиям в матчах, чтобы строки сессий и матчей не перемножались.
 SELECT date(p.match_started_at) dt,p.user_id,count(*) matches_cnt,  -- Берём дату начала матча и считаем участия конкретного игрока за день.
 sum(p.kills) kills,sum(p.deaths) deaths,sum(p.is_win) wins  -- Суммируем убийства, смерти и флаги победы игрока.
 FROM fact_match_players p WHERE p.match_started_at < :cutoff GROUP BY 1,2  -- Берём участия до границы среза и группируем их по дате и игроку.
), payments AS (  -- Отдельно готовим итоги по платежам за день.
 SELECT date(paid_at) dt,user_id,  -- Берём дату покупки и ID игрока.
 round(sum(CASE WHEN is_refunded=1 AND refunded_at < :cutoff THEN 0  -- Платёж, полностью возвращённый до границы среза, даёт ноль выручки в день покупки.
 ELSE amount_usd END),2) revenue_usd  -- Остальные суммы включаем в выручку. Дневной итог округляем до двух знаков.
 FROM fact_payments WHERE paid_at < :cutoff GROUP BY 1,2  -- Берём покупки до границы среза и группируем их по дате и игроку.
)  -- Завершаем подготовку трёх промежуточных наборов.
SELECT s.dt,s.user_id,s.sessions_cnt,s.playtime_sec,  -- Начинаем итоговую строку с даты, игрока, числа сессий и времени в игре.
 coalesce(m.matches_cnt,0),coalesce(m.kills,0),coalesce(m.deaths,0),  -- Подставляем участия в матчах, убийства и смерти. Если записей нет, ставим нули.
 coalesce(m.wins,0),coalesce(p.revenue_usd,0)  -- Подставляем победы и выручку. При отсутствии записей тоже ставим нули.
FROM sessions s LEFT JOIN matches m USING(dt,user_id)  -- Сохраняем все пары «активный день и игрок» из сессий. Матчи присоединяем по той же паре.
LEFT JOIN payments p USING(dt,user_id);  -- Присоединяем дневную выручку по дате и игроку. День с сессией попадёт в витрину и без покупки.
