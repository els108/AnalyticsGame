WITH users AS (
 SELECT user_id,CAST(registered_at AS DATE) cohort FROM lake.shooter.dim_users WHERE NOT is_bot AND NOT is_test
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort), payments AS (
 SELECT u.user_id,u.cohort,date_diff('day',u.cohort,CAST(p.paid_at AS DATE)) age,p.amount_usd revenue_usd
 FROM users u JOIN lake.shooter.fact_payments p ON p.user_id=u.user_id
 WHERE p.amount_usd>0 AND p.paid_at<CAST((SELECT date_add('day',1,max(dt)) FROM lake.shooter.dim_calendar) AS TIMESTAMP)
   AND NOT (p.is_refunded AND coalesce(p.refunded_at,p.paid_at)<CAST((SELECT date_add('day',1,max(dt)) FROM lake.shooter.dim_calendar) AS TIMESTAMP))
   AND date_diff('day',u.cohort,CAST(p.paid_at AS DATE)) BETWEEN 0 AND 29
), first_payment AS (SELECT user_id,cohort,min(age) age FROM payments GROUP BY user_id,cohort),
revenue_days AS (SELECT cohort,age,sum(revenue_usd) revenue FROM payments GROUP BY cohort,age),
payer_days AS (SELECT cohort,age,count(*) payers FROM first_payment GROUP BY cohort,age),
windows AS (SELECT cohort,cohort_size,n FROM cohorts CROSS JOIN UNNEST(sequence(1,30)) AS horizon(n)),
totals AS (
 SELECT w.cohort,w.cohort_size,w.n,
        sum(coalesce(r.revenue,0)) OVER(PARTITION BY w.cohort ORDER BY w.n ROWS UNBOUNDED PRECEDING) revenue,
        sum(coalesce(p.payers,0)) OVER(PARTITION BY w.cohort ORDER BY w.n ROWS UNBOUNDED PRECEDING) payers
 FROM windows w LEFT JOIN revenue_days r ON r.cohort=w.cohort AND r.age=w.n-1
 LEFT JOIN payer_days p ON p.cohort=w.cohort AND p.age=w.n-1
), mature AS (
 SELECT cohort,cohort_size,n,IF(date_add('day',n,cohort)<=(SELECT date_add('day', 1, max(dt)) FROM lake.shooter.dim_calendar),revenue,NULL) net_revenue,
        IF(date_add('day',n,cohort)<=(SELECT date_add('day', 1, max(dt)) FROM lake.shooter.dim_calendar),payers,NULL) payers FROM totals
)
SELECT *,cast(net_revenue AS DOUBLE)/cohort_size ltv,CAST(payers AS DOUBLE)/cohort_size conversion,
       cast(net_revenue AS DOUBLE)/nullif(payers,0) arppu FROM mature ORDER BY cohort,n;
