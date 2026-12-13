-- Sum cohort revenue and first-payer counts by day of life, then accumulate windows.
WITH RECURSIVE horizons(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM horizons WHERE n<30),
users AS MATERIALIZED (
 SELECT user_id,date(registered_at) cohort FROM dim_users
 WHERE NOT is_bot AND NOT is_test AND registered_at<:cutoff
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort),
payments AS MATERIALIZED (
 SELECT u.user_id,u.cohort,cast(julianday(a.dt)-julianday(u.cohort) AS INTEGER) age,a.revenue_usd
 FROM users u JOIN agg_user_daily a USING(user_id)
 WHERE a.revenue_usd>0 AND a.dt>=u.cohort AND a.dt<date(u.cohort,'+30 days') AND a.dt<date(:cutoff)
), revenues AS MATERIALIZED (SELECT cohort,age,sum(revenue_usd) revenue FROM payments GROUP BY cohort,age),
first_payer AS (SELECT user_id,cohort,min(age) age FROM payments GROUP BY user_id,cohort),
payers AS MATERIALIZED (SELECT cohort,age,count(*) cnt FROM first_payer GROUP BY cohort,age),
totals AS (
 SELECT c.cohort,c.cohort_size,h.n,
 coalesce((SELECT sum(revenue) FROM revenues r WHERE r.cohort=c.cohort AND r.age<h.n),0) revenue,
 coalesce((SELECT sum(cnt) FROM payers p WHERE p.cohort=c.cohort AND p.age<h.n),0) payers
 FROM cohorts c CROSS JOIN horizons h
)
SELECT cohort,cohort_size,n,
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN revenue END net_revenue,
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN payers END payers,
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*revenue/cohort_size END ltv,
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*payers/cohort_size END conversion,
 CASE WHEN date(cohort,'+'||n||' days')<=date(:cutoff) THEN 1.0*revenue/nullif(payers,0) END arppu
FROM totals ORDER BY cohort,n;
