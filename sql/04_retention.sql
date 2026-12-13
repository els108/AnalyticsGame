WITH RECURSIVE horizons(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM horizons WHERE n<30),
cohorts AS (
 SELECT date(registered_at) cohort,count(*) cohort_size FROM dim_users
 WHERE NOT is_bot AND NOT is_test AND registered_at < :cutoff GROUP BY 1
), retained AS (
 SELECT date(u.registered_at) cohort,h.n,
 count(DISTINCT CASE WHEN a.dt=date(u.registered_at,'+'||h.n||' days')
 THEN u.user_id END) classic_users,
 count(DISTINCT a.user_id) rolling_users
 FROM dim_users u CROSS JOIN horizons h
 LEFT JOIN agg_user_daily a ON a.user_id=u.user_id
 AND a.dt>=date(u.registered_at,'+'||h.n||' days')
 AND a.dt < date(:cutoff)
 WHERE NOT u.is_bot AND NOT u.is_test AND u.registered_at < :cutoff GROUP BY 1,2
)
SELECT c.cohort,c.cohort_size,r.n,
 CASE WHEN date(c.cohort,'+'||r.n||' days') < date(:cutoff)
 THEN 1.0*r.classic_users/c.cohort_size END classic_retention,
 CASE WHEN date(c.cohort,'+'||r.n||' days') < date(:cutoff)
 THEN 1.0*r.rolling_users/c.cohort_size END rolling_retention,
 CASE WHEN date(c.cohort,'+'||r.n||' days') < date(:cutoff)
 THEN 1.0-1.0*r.classic_users/c.cohort_size END classic_churn,
 CASE WHEN date(c.cohort,'+'||r.n||' days') < date(:cutoff)
 THEN 1.0-1.0*r.rolling_users/c.cohort_size END rolling_churn
FROM cohorts c JOIN retained r USING(cohort) ORDER BY c.cohort,r.n;
