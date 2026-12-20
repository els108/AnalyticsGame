WITH users AS (
 SELECT user_id,CAST(registered_at AS DATE) cohort FROM lake.shooter.dim_users WHERE NOT is_bot AND NOT is_test
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort), activity AS (
 SELECT u.user_id,u.cohort,date_diff('day',u.cohort,a.dt) age
 FROM users u JOIN lake.shooter.agg_user_daily a ON a.user_id=u.user_id WHERE a.dt>=u.cohort
), last_visit AS (SELECT user_id,cohort,max(age) age FROM activity GROUP BY user_id,cohort), classic AS (
 SELECT cohort,age,count(*) players FROM activity WHERE age<=30 GROUP BY cohort,age
), last_counts AS (SELECT cohort,age,count(*) players FROM last_visit GROUP BY cohort,age), windows AS (
 SELECT cohort,cohort_size,n FROM cohorts CROSS JOIN UNNEST(sequence(0,30)) AS horizon(n)
), rolling AS (
 SELECT w.cohort,w.n,sum(l.players) players FROM windows w
 LEFT JOIN last_counts l ON l.cohort=w.cohort AND l.age>=w.n GROUP BY w.cohort,w.n
), rates AS (
 SELECT w.cohort,w.cohort_size,w.n,
        IF(date_add('day',w.n,w.cohort)<(SELECT date_add('day', 1, max(dt)) FROM lake.shooter.dim_calendar),CAST(coalesce(c.players,0) AS DOUBLE)/w.cohort_size,NULL) classic_retention,
        IF(date_add('day',w.n,w.cohort)<(SELECT date_add('day', 1, max(dt)) FROM lake.shooter.dim_calendar),CAST(coalesce(r.players,0) AS DOUBLE)/w.cohort_size,NULL) rolling_retention
 FROM windows w LEFT JOIN classic c ON c.cohort=w.cohort AND c.age=w.n
 LEFT JOIN rolling r ON r.cohort=w.cohort AND r.n=w.n
)
SELECT *,1-classic_retention classic_churn,1-rolling_retention rolling_churn FROM rates ORDER BY cohort,n;
