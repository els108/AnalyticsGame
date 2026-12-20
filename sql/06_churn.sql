WITH horizons AS (SELECT n FROM UNNEST(ARRAY[1,3,7,14,30]) AS horizon(n)), users AS (
 SELECT user_id,CAST(registered_at AS DATE) cohort FROM lake.shooter.dim_users
 WHERE NOT is_bot AND NOT is_test AND date_add('day',30,CAST(registered_at AS DATE))<(SELECT date_add('day', 1, max(dt)) FROM lake.shooter.dim_calendar)
), last_in_window AS (
 SELECT u.user_id,u.cohort,max(date_diff('day',u.cohort,a.dt)) age FROM users u
 LEFT JOIN lake.shooter.agg_user_daily a ON a.user_id=u.user_id AND date_diff('day',u.cohort,a.dt) BETWEEN 0 AND 30
 GROUP BY u.user_id,u.cohort
)
SELECT cohort,n,1-CAST(count_if(age>=n) AS DOUBLE)/count(*) churn FROM last_in_window CROSS JOIN horizons
GROUP BY cohort,n ORDER BY cohort,n;
