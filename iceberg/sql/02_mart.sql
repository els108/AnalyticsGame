-- Готовим один итог на игрока и дату начала сессии.
WITH sessions AS (
 SELECT to_date(s.started_at) dt,s.user_id,count(*) sessions_cnt,
        sum(greatest(0L,unix_seconds(least(coalesce(s.ended_at,${cutoff}),${cutoff}))
                       -unix_seconds(s.started_at))) playtime_sec
 FROM lake.shooter.fact_sessions s JOIN lake.shooter.dim_users u USING(user_id)
 WHERE NOT u.is_bot AND NOT u.is_test AND s.started_at<${cutoff}
 GROUP BY to_date(s.started_at),s.user_id
), matches AS (
 SELECT to_date(match_started_at) dt,user_id,count(*) matches_cnt,
        sum(kills) kills,sum(deaths) deaths,count_if(is_win) wins
 FROM lake.shooter.fact_match_players WHERE match_started_at<${cutoff}
 GROUP BY to_date(match_started_at),user_id
), payments AS (
 SELECT to_date(paid_at) dt,user_id,
        sum(CASE WHEN is_refunded AND coalesce(refunded_at,paid_at)<${cutoff} THEN 0 ELSE amount_usd END) revenue_usd
 FROM lake.shooter.fact_payments WHERE paid_at<${cutoff}
 GROUP BY to_date(paid_at),user_id
)
SELECT s.dt,s.user_id,s.sessions_cnt,s.playtime_sec,
       coalesce(m.matches_cnt,0L) matches_cnt,coalesce(m.kills,0L) kills,
       coalesce(m.deaths,0L) deaths,coalesce(m.wins,0L) wins,
       cast(coalesce(p.revenue_usd,0) AS DECIMAL(12,2)) revenue_usd
FROM sessions s LEFT JOIN matches m USING(dt,user_id)
LEFT JOIN payments p USING(dt,user_id)
