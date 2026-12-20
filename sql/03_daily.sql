WITH base AS (
 SELECT c.dt,count(a.user_id) dau,coalesce(sum(a.sessions_cnt),0) sessions,
        coalesce(sum(a.playtime_sec),0) playtime_sec,coalesce(sum(a.matches_cnt),0) matches,
        coalesce(sum(a.revenue_usd),0) revenue,
        count_if(a.revenue_usd>0) payers,count_if(CAST(u.registered_at AS DATE)=c.dt) new_active_users
 FROM lake.shooter.dim_calendar c LEFT JOIN lake.shooter.agg_user_daily a ON a.dt=c.dt
 LEFT JOIN lake.shooter.dim_users u ON u.user_id=a.user_id
 GROUP BY c.dt
), registrations AS (
 SELECT CAST(registered_at AS DATE) dt,count(*) new_users FROM lake.shooter.dim_users
 WHERE NOT is_bot AND NOT is_test GROUP BY CAST(registered_at AS DATE)
), audience AS (
 SELECT c.dt,count(DISTINCT IF(a.dt>=date_add('day',-6,c.dt),a.user_id,NULL)) wau,
        count(DISTINCT a.user_id) mau
 FROM lake.shooter.agg_user_daily a
 JOIN lake.shooter.dim_calendar c ON c.dt BETWEEN a.dt AND date_add('day',29,a.dt)
 GROUP BY c.dt
), ratios AS (
 SELECT b.*,coalesce(r.new_users,0) new_users,coalesce(w.wau,0) wau,coalesce(w.mau,0) mau,
        dau-new_active_users returning_users,CAST(dau AS DOUBLE)/nullif(w.mau,0) stickiness,
        CAST(sessions AS DOUBLE)/nullif(dau,0) sessions_per_dau,CAST(playtime_sec AS DOUBLE)/nullif(sessions,0) avg_session_length_sec,
        CAST(playtime_sec AS DOUBLE)/nullif(dau,0) playtime_per_dau_sec,CAST(matches AS DOUBLE)/nullif(dau,0) matches_per_dau,
        CAST(payers AS DOUBLE)/nullif(dau,0) paying_share,cast(revenue AS DOUBLE)/nullif(dau,0) arpdau,
        cast(revenue AS DOUBLE)/nullif(payers,0) arppu
 FROM base b LEFT JOIN registrations r ON r.dt=b.dt LEFT JOIN audience w ON w.dt=b.dt
)
SELECT *,avg(stickiness) OVER(ORDER BY dt ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) stickiness_ma7
FROM ratios ORDER BY dt;
