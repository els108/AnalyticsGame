-- Aggregate each user-day once; avoid expanding all user-days over 31 horizons.
WITH RECURSIVE horizons(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM horizons WHERE n<30),
users AS MATERIALIZED (
 SELECT user_id,date(registered_at) cohort FROM dim_users
 WHERE NOT is_bot AND NOT is_test AND registered_at<:cutoff
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort),
activity AS MATERIALIZED (
 SELECT u.user_id,u.cohort,cast(julianday(a.dt)-julianday(u.cohort) AS INTEGER) age
 FROM users u JOIN agg_user_daily a USING(user_id)
 WHERE a.dt>=u.cohort AND a.dt<date(:cutoff)
), classic AS MATERIALIZED (
 SELECT cohort,age,count(*) cnt FROM activity WHERE age<=30 GROUP BY cohort,age
), last_visit AS (SELECT user_id,cohort,max(age) age FROM activity GROUP BY user_id,cohort),
last_counts AS MATERIALIZED (SELECT cohort,age,count(*) cnt FROM last_visit GROUP BY cohort,age),
counts AS (
 SELECT c.cohort,c.cohort_size,h.n,coalesce(x.cnt,0) classic_users,
 coalesce((SELECT sum(cnt) FROM last_counts l WHERE l.cohort=c.cohort AND l.age>=h.n),0) rolling_users
 FROM cohorts c CROSS JOIN horizons h LEFT JOIN classic x ON x.cohort=c.cohort AND x.age=h.n
)
SELECT cohort,cohort_size,n,
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0*classic_users/cohort_size END classic_retention,
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0*rolling_users/cohort_size END rolling_retention,
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0-1.0*classic_users/cohort_size END classic_churn,
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0-1.0*rolling_users/cohort_size END rolling_churn
FROM counts ORDER BY cohort,n;
