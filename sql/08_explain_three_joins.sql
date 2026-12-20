-- Запустить через подключение Trino в DBeaver. Запрос читает Iceberg.
EXPLAIN ANALYZE
WITH sessions AS (
 SELECT CAST(s.started_at AS DATE) dt,s.user_id,count(*) sessions_cnt
 FROM lake.shooter.fact_sessions s JOIN lake.shooter.dim_users u ON u.user_id=s.user_id
 WHERE NOT u.is_bot AND NOT u.is_test
 GROUP BY CAST(s.started_at AS DATE),s.user_id
), matches AS (
 SELECT CAST(match_started_at AS DATE) dt,user_id,count(*) matches_cnt FROM lake.shooter.fact_match_players
 GROUP BY CAST(match_started_at AS DATE),user_id
), payments AS (
 SELECT CAST(paid_at AS DATE) dt,user_id,sum(amount_usd) gross_revenue FROM lake.shooter.fact_payments
 GROUP BY CAST(paid_at AS DATE),user_id
)
SELECT s.dt,s.user_id,s.sessions_cnt,coalesce(m.matches_cnt,0) matches_cnt,
       coalesce(p.gross_revenue,0) gross_revenue
FROM sessions s LEFT JOIN matches m ON m.dt=s.dt AND m.user_id=s.user_id
LEFT JOIN payments p ON p.dt=s.dt AND p.user_id=s.user_id;
