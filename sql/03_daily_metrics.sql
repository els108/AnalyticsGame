WITH base AS (
 SELECT c.dt,count(a.user_id) dau,coalesce(sum(a.sessions_cnt),0) sessions,
 coalesce(sum(a.playtime_sec),0) playtime_sec,
 coalesce(sum(a.matches_cnt),0) matches,
 coalesce(sum(a.revenue_usd),0) revenue,
 sum(CASE WHEN a.revenue_usd>0 THEN 1 ELSE 0 END) payers,
 sum(CASE WHEN date(u.registered_at)=c.dt THEN 1 ELSE 0 END) new_active_users,
 (SELECT count(*) FROM dim_users n WHERE NOT n.is_bot AND NOT n.is_test
 AND date(n.registered_at)=c.dt) new_users,
 (SELECT count(DISTINCT user_id) FROM agg_user_daily w
 WHERE w.dt BETWEEN date(c.dt,'-6 days') AND c.dt) wau,
 (SELECT count(DISTINCT user_id) FROM agg_user_daily m
 WHERE m.dt BETWEEN date(c.dt,'-29 days') AND c.dt) mau
 FROM dim_calendar c LEFT JOIN agg_user_daily a USING(dt)
 LEFT JOIN dim_users u USING(user_id)
 WHERE c.dt < date(:cutoff) GROUP BY c.dt
), ratios AS (
 SELECT *,dau-new_active_users returning_users,
 1.0*dau/nullif(mau,0) stickiness,
 1.0*sessions/nullif(dau,0) sessions_per_dau,
 1.0*playtime_sec/nullif(sessions,0) avg_session_length_sec,
 1.0*playtime_sec/nullif(dau,0) playtime_per_dau_sec,
 1.0*matches/nullif(dau,0) matches_per_dau,
 1.0*payers/nullif(dau,0) paying_share,
 1.0*revenue/nullif(dau,0) arpdau,
 1.0*revenue/nullif(payers,0) arppu FROM base
)
SELECT *,avg(stickiness) OVER(ORDER BY dt ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
 stickiness_ma7 FROM ratios ORDER BY dt;
