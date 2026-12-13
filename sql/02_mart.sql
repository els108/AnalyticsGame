-- :cutoff is exclusive: 00:00:00 UTC after the last complete day.
DELETE FROM agg_user_daily;
INSERT INTO agg_user_daily
WITH sessions AS (
 SELECT date(s.started_at) dt,s.user_id,count(*) sessions_cnt,
 sum(max(0,cast(round((julianday(min(coalesce(s.ended_at,:cutoff),:cutoff))-
 julianday(s.started_at))*86400) AS INTEGER))) playtime_sec
 FROM fact_sessions s JOIN dim_users u USING(user_id)
 WHERE NOT u.is_bot AND NOT u.is_test AND s.started_at < :cutoff
 GROUP BY 1,2
), matches AS (
 SELECT date(p.match_started_at) dt,p.user_id,count(*) matches_cnt,
 sum(p.kills) kills,sum(p.deaths) deaths,sum(p.is_win) wins
 FROM fact_match_players p WHERE p.match_started_at < :cutoff GROUP BY 1,2
), payments AS (
 SELECT date(paid_at) dt,user_id,
 round(sum(CASE WHEN is_refunded=1 AND refunded_at < :cutoff THEN 0
 ELSE amount_usd END),2) revenue_usd
 FROM fact_payments WHERE paid_at < :cutoff GROUP BY 1,2
)
SELECT s.dt,s.user_id,s.sessions_cnt,s.playtime_sec,
 coalesce(m.matches_cnt,0),coalesce(m.kills,0),coalesce(m.deaths,0),
 coalesce(m.wins,0),coalesce(p.revenue_usd,0)
FROM sessions s LEFT JOIN matches m USING(dt,user_id)
LEFT JOIN payments p USING(dt,user_id);
