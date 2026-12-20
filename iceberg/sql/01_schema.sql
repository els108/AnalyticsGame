CREATE NAMESPACE IF NOT EXISTS lake.shooter;
CREATE NAMESPACE IF NOT EXISTS lake.shooter;

CREATE TABLE IF NOT EXISTS lake.shooter.dim_users (
 user_id BIGINT NOT NULL, registered_at TIMESTAMP NOT NULL, platform STRING,
 country STRING, install_source STRING, campaign_id STRING, is_bot BOOLEAN, is_test BOOLEAN
) USING iceberg;
CREATE TABLE IF NOT EXISTS lake.shooter.dim_calendar (dt DATE NOT NULL) USING iceberg;
CREATE TABLE IF NOT EXISTS lake.shooter.fact_sessions (
 session_id STRING NOT NULL, user_id BIGINT, started_at TIMESTAMP, ended_at TIMESTAMP,
 platform STRING, app_version STRING
) USING iceberg PARTITIONED BY (days(started_at));
CREATE TABLE IF NOT EXISTS lake.shooter.fact_matches (
 match_id STRING NOT NULL, mode STRING, map STRING, region STRING, started_at TIMESTAMP, ended_at TIMESTAMP
) USING iceberg PARTITIONED BY (days(started_at));
CREATE TABLE IF NOT EXISTS lake.shooter.fact_match_players (
 match_id STRING NOT NULL, user_id BIGINT NOT NULL, match_started_at TIMESTAMP, mode STRING,
 kills INT, deaths INT, assists INT, damage INT, is_win BOOLEAN, queue_time_sec INT, left_early BOOLEAN, skill_rating INT
) USING iceberg PARTITIONED BY (days(match_started_at));
CREATE TABLE IF NOT EXISTS lake.shooter.fact_payments (
 payment_id STRING NOT NULL, user_id BIGINT, paid_at TIMESTAMP, amount_usd DECIMAL(12,2),
 product_id STRING, is_refunded BOOLEAN, refunded_at TIMESTAMP
) USING iceberg PARTITIONED BY (days(paid_at));
CREATE TABLE IF NOT EXISTS lake.shooter.fact_events (
 event_id STRING NOT NULL, event_ts TIMESTAMP, user_id BIGINT, session_id STRING,
 event_name STRING, app_version STRING, platform STRING, props MAP<STRING,STRING>
) USING iceberg PARTITIONED BY (days(event_ts))
TBLPROPERTIES ('write.parquet.compression-codec'='zstd');
CREATE TABLE IF NOT EXISTS lake.shooter.agg_user_daily (
 dt DATE NOT NULL,user_id BIGINT NOT NULL,sessions_cnt INT,playtime_sec BIGINT,
 matches_cnt INT,kills INT,deaths INT,wins INT,revenue_usd DECIMAL(12,2)
) USING iceberg PARTITIONED BY (dt);
