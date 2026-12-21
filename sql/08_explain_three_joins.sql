-- Полная дневная витрина на полноразмерном срезе из релиза v1.1.0-full.
-- Cutoff исключающий и соответствует дню после последней даты dim_calendar.
EXPLAIN ANALYZE
WITH bounds(cutoff) AS (
    VALUES TIMESTAMP '2026-09-29 00:00:00 UTC'
),
sessions AS (
    SELECT CAST(s.started_at AS DATE) AS dt,
           s.user_id,
           count(*) AS sessions_cnt,
           sum(greatest(BIGINT '0', date_diff('second',
               date_trunc('second', s.started_at),
               date_trunc('second', least(coalesce(s.ended_at, b.cutoff), b.cutoff))
           ))) AS playtime_sec
    FROM lake.shooter.fact_sessions s
    JOIN lake.shooter.dim_users u ON u.user_id = s.user_id
    CROSS JOIN bounds b
    WHERE NOT u.is_bot AND NOT u.is_test AND s.started_at < b.cutoff
    GROUP BY CAST(s.started_at AS DATE), s.user_id
),
matches AS (
    SELECT CAST(m.match_started_at AS DATE) AS dt,
           m.user_id,
           count(*) AS matches_cnt,
           sum(m.kills) AS kills,
           sum(m.deaths) AS deaths,
           count_if(m.is_win) AS wins
    FROM lake.shooter.fact_match_players m
    CROSS JOIN bounds b
    WHERE m.match_started_at < b.cutoff
    GROUP BY CAST(m.match_started_at AS DATE), m.user_id
),
payments AS (
    SELECT CAST(p.paid_at AS DATE) AS dt,
           p.user_id,
           sum(CASE
               WHEN p.is_refunded AND coalesce(p.refunded_at, p.paid_at) < b.cutoff
                   THEN DECIMAL '0.00'
               ELSE p.amount_usd
           END) AS revenue_usd
    FROM lake.shooter.fact_payments p
    CROSS JOIN bounds b
    WHERE p.paid_at < b.cutoff
    GROUP BY CAST(p.paid_at AS DATE), p.user_id
)
SELECT s.dt,
       s.user_id,
       CAST(s.sessions_cnt AS INTEGER) AS sessions_cnt,
       s.playtime_sec,
       CAST(coalesce(m.matches_cnt, 0) AS INTEGER) AS matches_cnt,
       CAST(coalesce(m.kills, 0) AS INTEGER) AS kills,
       CAST(coalesce(m.deaths, 0) AS INTEGER) AS deaths,
       CAST(coalesce(m.wins, 0) AS INTEGER) AS wins,
       CAST(coalesce(p.revenue_usd, DECIMAL '0.00') AS DECIMAL(12,2)) AS revenue_usd
FROM sessions s
LEFT JOIN matches m ON m.dt = s.dt AND m.user_id = s.user_id
LEFT JOIN payments p ON p.dt = s.dt AND p.user_id = s.user_id;
