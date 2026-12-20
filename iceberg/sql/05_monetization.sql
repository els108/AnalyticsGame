WITH users AS (
 SELECT user_id,to_date(registered_at) cohort FROM lake.shooter.dim_users WHERE NOT is_bot AND NOT is_test
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort), payments AS (
 SELECT u.user_id,u.cohort,datediff(to_date(p.paid_at),u.cohort) age,p.amount_usd revenue_usd
 FROM users u JOIN lake.shooter.fact_payments p USING(user_id)
 WHERE p.amount_usd>0 AND p.paid_at<${cutoff}
   AND NOT (p.is_refunded AND coalesce(p.refunded_at,p.paid_at)<${cutoff})
   AND datediff(to_date(p.paid_at),u.cohort) BETWEEN 0 AND 29
), first_payment AS (SELECT user_id,cohort,min(age) age FROM payments GROUP BY user_id,cohort),
revenue_days AS (SELECT cohort,age,sum(revenue_usd) revenue FROM payments GROUP BY cohort,age),
payer_days AS (SELECT cohort,age,count(*) payers FROM first_payment GROUP BY cohort,age),
windows AS (SELECT cohort,cohort_size,explode(sequence(1,30)) n FROM cohorts),
totals AS (
 SELECT w.cohort,w.cohort_size,w.n,
        sum(coalesce(r.revenue,0)) OVER(PARTITION BY w.cohort ORDER BY w.n ROWS UNBOUNDED PRECEDING) revenue,
        sum(coalesce(p.payers,0)) OVER(PARTITION BY w.cohort ORDER BY w.n ROWS UNBOUNDED PRECEDING) payers
 FROM windows w LEFT JOIN revenue_days r ON r.cohort=w.cohort AND r.age=w.n-1
 LEFT JOIN payer_days p ON p.cohort=w.cohort AND p.age=w.n-1
), mature AS (
 SELECT cohort,cohort_size,n,IF(date_add(cohort,n)<=to_date(${cutoff}),revenue,NULL) net_revenue,
        IF(date_add(cohort,n)<=to_date(${cutoff}),payers,NULL) payers FROM totals
)
SELECT *,cast(net_revenue AS DOUBLE)/cohort_size ltv,payers/cohort_size conversion,
       cast(net_revenue AS DOUBLE)/nullif(payers,0) arppu FROM mature ORDER BY cohort,n
