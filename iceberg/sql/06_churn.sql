WITH horizons AS (SELECT explode(array(1,3,7,14,30)) n), users AS (
 SELECT user_id,to_date(registered_at) cohort FROM lake.shooter.dim_users
 WHERE NOT is_bot AND NOT is_test AND date_add(to_date(registered_at),30)<to_date(${cutoff})
), last_in_window AS (
 SELECT u.user_id,u.cohort,max(datediff(a.dt,u.cohort)) age FROM users u
 LEFT JOIN lake.shooter.agg_user_daily a ON a.user_id=u.user_id AND datediff(a.dt,u.cohort) BETWEEN 0 AND 30
 GROUP BY u.user_id,u.cohort
)
SELECT cohort,n,1-count_if(age>=n)/count(*) churn FROM last_in_window CROSS JOIN horizons
GROUP BY cohort,n ORDER BY cohort,n
