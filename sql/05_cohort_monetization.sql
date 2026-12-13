WITH RECURSIVE horizons(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM horizons WHERE n<30),
cohorts AS (
 SELECT date(registered_at) cohort,count(*) cohort_size FROM dim_users
 WHERE NOT is_bot AND NOT is_test AND registered_at<:cutoff GROUP BY 1
), totals AS (
 SELECT date(u.registered_at) cohort,h.n,
 coalesce(sum(a.revenue_usd),0) net_revenue,
 count(DISTINCT CASE WHEN a.revenue_usd>0 THEN a.user_id END) payers
 FROM dim_users u CROSS JOIN horizons h
 LEFT JOIN agg_user_daily a ON a.user_id=u.user_id
 AND a.dt>=date(u.registered_at) AND a.dt<date(u.registered_at,'+'||h.n||' days')
 WHERE NOT u.is_bot AND NOT u.is_test AND u.registered_at<:cutoff GROUP BY 1,2
)
SELECT c.cohort,c.cohort_size,t.n,
 CASE WHEN date(c.cohort,'+'||t.n||' days')<=date(:cutoff) THEN net_revenue END net_revenue,
 CASE WHEN date(c.cohort,'+'||t.n||' days')<=date(:cutoff) THEN payers END payers,
 CASE WHEN date(c.cohort,'+'||t.n||' days')<=date(:cutoff) THEN 1.0*net_revenue/cohort_size END ltv,
 CASE WHEN date(c.cohort,'+'||t.n||' days')<=date(:cutoff) THEN 1.0*payers/cohort_size END conversion,
 CASE WHEN date(c.cohort,'+'||t.n||' days')<=date(:cutoff) THEN 1.0*net_revenue/nullif(payers,0) END arppu
FROM cohorts c JOIN totals t USING(cohort) ORDER BY c.cohort,t.n;
