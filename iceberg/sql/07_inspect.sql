-- Метаданные Iceberg. Сумма размеров берётся из файлов действующего снимка.
SHOW TABLES IN lake.shooter;
SHOW TABLES IN lake.shooter;
SHOW CREATE TABLE lake.shooter.fact_events;
SELECT snapshot_id,committed_at,operation FROM lake.shooter."fact_events$snapshots" ORDER BY committed_at;
SELECT count(*) data_files,sum(record_count) event_rows,sum(file_size_in_bytes) bytes
FROM lake.shooter."fact_events$files" WHERE content=0;
SELECT event_id,event_ts,user_id,event_name,props FROM lake.shooter.fact_events LIMIT 10;
