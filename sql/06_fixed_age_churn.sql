-- Comparable rolling churn: all cohorts observed through D30, not through today.
WITH horizons(n) AS (VALUES(1),(3),(7),(14),(30))
SELECT date(u.registered_at) cohort,h.n,
 1.0-count(DISTINCT a.user_id)*1.0/count(DISTINCT u.user_id) churn
FROM dim_users u CROSS JOIN horizons h
LEFT JOIN agg_user_daily a ON a.user_id=u.user_id
 AND a.dt BETWEEN date(u.registered_at,'+'||h.n||' days') AND date(u.registered_at,'+30 days')
WHERE NOT u.is_bot AND NOT u.is_test
 AND date(u.registered_at,'+30 days')<date(:cutoff)
GROUP BY 1,2 ORDER BY 1,2;
