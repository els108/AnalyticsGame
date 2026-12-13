-- Run in sqlite3 data/shooter_8gb.sqlite (does not modify the database).
PRAGMA page_size;
PRAGMA page_count;
PRAGMA freelist_count;
PRAGMA quick_check;
PRAGMA foreign_key_check;

SELECT 'dim_users' table_name,count(*) rows FROM dim_users
UNION ALL SELECT 'fact_sessions',count(*) FROM fact_sessions
UNION ALL SELECT 'fact_events',count(*) FROM fact_events
UNION ALL SELECT 'fact_matches',count(*) FROM fact_matches
UNION ALL SELECT 'fact_match_players',count(*) FROM fact_match_players
UNION ALL SELECT 'fact_payments',count(*) FROM fact_payments
UNION ALL SELECT 'agg_user_daily',count(*) FROM agg_user_daily
UNION ALL SELECT 'dim_calendar',count(*) FROM dim_calendar;

SELECT min(started_at) first_session,max(ended_at) last_session FROM fact_sessions;
SELECT event_name,count(*) events FROM fact_events GROUP BY event_name;
SELECT event_id,event_ts,user_id,session_id,event_name,props FROM fact_events LIMIT 10;

-- Empty result expected: ten players, five winners, kills = deaths.
SELECT match_id,count(*) players,sum(is_win) winners,sum(kills)-sum(deaths) balance
FROM fact_match_players GROUP BY match_id
HAVING count(*)<>10 OR sum(is_win)<>5 OR sum(kills)<>sum(deaths);
