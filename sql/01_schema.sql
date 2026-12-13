PRAGMA foreign_keys = ON;
CREATE TABLE dim_users (
 user_id INTEGER PRIMARY KEY, registered_at TEXT NOT NULL,
 platform TEXT NOT NULL CHECK(platform IN ('pc','ps','xbox','mobile')),
 country TEXT NOT NULL, install_source TEXT NOT NULL,
 campaign_id TEXT, is_bot INTEGER NOT NULL CHECK(is_bot IN (0,1)),
 is_test INTEGER NOT NULL CHECK(is_test IN (0,1))
);
CREATE TABLE fact_sessions (
 session_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES dim_users,
 started_at TEXT NOT NULL, ended_at TEXT,
 platform TEXT NOT NULL, app_version TEXT NOT NULL,
 CHECK(ended_at IS NULL OR ended_at >= started_at)
);
CREATE TABLE fact_events (
 event_id TEXT PRIMARY KEY, event_ts TEXT NOT NULL,
 user_id INTEGER NOT NULL REFERENCES dim_users,
 session_id TEXT NOT NULL REFERENCES fact_sessions,
 event_name TEXT NOT NULL, app_version TEXT NOT NULL,
 platform TEXT NOT NULL, props TEXT NOT NULL CHECK(json_valid(props))
);
CREATE TABLE fact_matches (
 match_id TEXT PRIMARY KEY, mode TEXT NOT NULL, map TEXT NOT NULL,
 region TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT NOT NULL,
 CHECK(ended_at >= started_at)
);
CREATE TABLE fact_match_players (
 match_id TEXT NOT NULL REFERENCES fact_matches,
 user_id INTEGER NOT NULL REFERENCES dim_users,
 match_started_at TEXT NOT NULL, mode TEXT NOT NULL,
 kills INTEGER NOT NULL, deaths INTEGER NOT NULL, assists INTEGER NOT NULL,
 damage INTEGER NOT NULL, is_win INTEGER NOT NULL,
 queue_time_sec INTEGER NOT NULL, left_early INTEGER NOT NULL,
 skill_rating INTEGER NOT NULL, PRIMARY KEY(match_id,user_id)
);
CREATE TABLE fact_payments (
 payment_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES dim_users,
 paid_at TEXT NOT NULL, amount_usd DECIMAL(12,2) NOT NULL CHECK(amount_usd>=0),
 product_id TEXT NOT NULL, is_refunded INTEGER NOT NULL CHECK(is_refunded IN (0,1)),
 refunded_at TEXT, CHECK((is_refunded=0 AND refunded_at IS NULL) OR
 (is_refunded=1 AND refunded_at >= paid_at))
);
CREATE TABLE dim_calendar (dt TEXT PRIMARY KEY);
CREATE TABLE agg_user_daily (
 dt TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES dim_users,
 sessions_cnt INTEGER NOT NULL, playtime_sec INTEGER NOT NULL,
 matches_cnt INTEGER NOT NULL, kills INTEGER NOT NULL, deaths INTEGER NOT NULL,
 wins INTEGER NOT NULL, revenue_usd DECIMAL(12,2) NOT NULL,
 PRIMARY KEY(dt,user_id)
);
CREATE INDEX ix_sessions_user_time ON fact_sessions(user_id,started_at);
CREATE INDEX ix_payments_user_time ON fact_payments(user_id,paid_at);
CREATE INDEX ix_daily_user_date ON agg_user_daily(user_id,dt);
