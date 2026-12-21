"""Generate synthetic facts, write Iceberg snapshots and export the dashboard."""
import csv
import json
import os
import sys
from contextlib import ExitStack
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from pyspark.sql import SparkSession

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from behaviour_model import START, day_facts, player_model

RAW_FACTS = ('dim_users', 'dim_calendar', 'fact_sessions', 'fact_matches',
             'fact_match_players', 'fact_payments')
TABLES = ['lake.shooter.' + name for name in (*RAW_FACTS, 'fact_events')]
TABLES.append('lake.shooter.agg_user_daily')
OUTPUT = Path('/export/results')
GIB = 1024 ** 3
EVENT_INTERVAL = 60


def load_facts(spark, settings):
    # JSON files on local scratch are a bounded transport to Spark, then removed.
    users, days, seed = (settings[k] for k in ('users', 'days', 'seed'))
    records, people = player_model(users, days, seed)
    with TemporaryDirectory(prefix='shooter-') as scratch:
        scratch = Path(scratch)
        schemas = {name: spark.table('lake.shooter.' + name).schema for name in RAW_FACTS}
        with ExitStack() as stack:
            streams = {name: stack.enter_context((scratch / name).open('w', encoding='utf-8'))
                       for name in RAW_FACTS}

            def save(name, rows):
                schema = schemas[name]
                for row in rows:
                    doc = dict(zip(schema.names, row, strict=True))
                    for column in ('is_bot', 'is_test', 'is_refunded', 'is_win', 'left_early'):
                        if column in doc:
                            doc[column] = bool(doc[column])
                    streams[name].write(json.dumps(doc) + '\n')

            save('dim_users', records)
            save('dim_calendar', [((START + timedelta(days=n)).isoformat(),) for n in range(days)])
            sid = mid = 0
            for day in range(days):
                facts, sid, mid = day_facts(day, people, seed, sid, mid)
                for name, rows in facts.items():
                    save(name, rows)
                if day % 20 == 0:
                    print(f'Generation: day {day + 1}/{days}, sessions={sid:,}')
        for name in RAW_FACTS:
            print(f'Writing Iceberg lake.shooter.{name}')
            spark.read.schema(schemas[name]).json(str(scratch / name)).createOrReplaceTempView('staged')
            spark.sql(f'INSERT OVERWRITE lake.shooter.{name} SELECT * FROM staged')


def table_state(name):
    name = name.split('.')[-1]
    with urlopen(f'http://iceberg-rest:8181/v1/namespaces/shooter/tables/{name}', timeout=10) as response:
        return json.load(response)


def snapshot_summary(table):
    meta = table_state(table)['metadata']
    current = meta.get('current-snapshot-id')
    return next((snap['summary'] for snap in meta.get('snapshots', [])
                 if snap['snapshot-id'] == current), {})


def data_bytes():
    return sum(int(snapshot_summary(table).get('total-files-size', 0)) for table in TABLES)



def append_events(spark, phase, since=None):
    # Each phase adds a new time offset within each minute. IDs stay unique.
    offset = (phase * 17) % EVENT_INTERVAL
    date_filter = f"AND started_at >= TIMESTAMP '{since} 00:00:00'" if since else ""
    spark.sql(f'''
      INSERT INTO lake.shooter.fact_events
      WITH ticks AS (
        SELECT *,explode(sequence({offset},cast(unix_seconds(ended_at)-unix_seconds(started_at)-1 AS INT),
                                  {EVENT_INTERVAL})) sec
        FROM lake.shooter.fact_sessions WHERE unix_seconds(ended_at)-unix_seconds(started_at)>{offset} {date_filter}
      ), records AS (
        SELECT *,concat(session_id,':',sec) event_id,xxhash64(session_id,sec) h,
          timestamp_seconds(unix_seconds(started_at)+sec) event_ts
        FROM ticks
      )
      SELECT event_id,event_ts,user_id,session_id,
             element_at(array('position_tick','weapon_fired','damage_dealt','ability_used','performance_tick'),
                        cast(1+pmod(h,5) AS INT)), app_version,platform,
             map('seconds_since_start',cast(sec AS STRING),
                 'sequence',cast(sec DIV {EVENT_INTERVAL} AS STRING),
                 'x_m',cast(pmod(xxhash64(h,'x'),1000000)/1000.0 AS STRING),
                 'y_m',cast(pmod(xxhash64(h,'y'),1000000)/1000.0 AS STRING),
                 'z_m',cast(pmod(xxhash64(h,'z'),50000)/1000.0 AS STRING),
                 'yaw_deg',cast(pmod(xxhash64(h,'yaw'),36000)/100.0 AS STRING),
                 'speed_mps',cast(pmod(xxhash64(h,'speed'),900)/100.0 AS STRING),
                 'health',cast(pmod(xxhash64(h,'health'),101) AS STRING),
                 'ammo',cast(pmod(xxhash64(h,'ammo'),31) AS STRING),
                 'fps',cast(45+pmod(xxhash64(h,'fps'),160) AS STRING),
                 'latency_ms',cast(10+pmod(xxhash64(h,'ping'),120) AS STRING),
                 'weapon',element_at(array('assault_rifle','sniper','smg'),cast(1+pmod(h,3) AS INT)),
                 'damage',cast(pmod(xxhash64(h,'damage'),101) AS STRING))
      FROM records
    ''')


def encode(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(type(value))


def export(spark, sql, settings, cutoff, size):
    datasets = {key: [row.asDict() for row in spark.sql(sql(file)).collect()] for key, file in (
        ('daily', '03_daily.sql'), ('retention', '04_retention.sql'),
        ('cohorts', '05_monetization.sql'), ('fixed_churn', '06_churn.sql'))}
    histogram = spark.sql('''SELECT dt,least(cast(playtime_sec/1800 AS INT),8) bucket,count(*) users
                             FROM lake.shooter.agg_user_daily GROUP BY dt,bucket ORDER BY dt,bucket''')
    datasets['histogram'] = [row.asDict() for row in histogram.collect()]
    counts = {name.split('.')[-1]: spark.table(name).count() for name in TABLES
              if not name.endswith('.fact_events')}
    counts['fact_events'] = int(snapshot_summary('fact_events')['total-records'])
    duplicates = spark.sql('''SELECT count(*) FROM (SELECT dt,user_id FROM lake.shooter.agg_user_daily
                             GROUP BY dt,user_id HAVING count(*)>1)''').first()[0]
    checks = {
        'iceberg_data_volume': size >= settings['target_bytes'],
        'fact_tables_populated': all(counts[name] > 0 for name in counts),
        'unique_player_day': duplicates == 0,
        'daily_calendar_complete': len(datasets['daily']) == settings['days'],
        'audience_windows': all(0 <= r['dau'] <= r['wau'] <= r['mau'] for r in datasets['daily']),
        'retention_range': all(r['classic_retention'] is None or
            0 <= r['classic_retention'] <= r['rolling_retention'] <= 1 for r in datasets['retention']),
        'daily_monetization_identity': all(r['arppu'] is None or abs(r['arpdau'] - r['paying_share'] * r['arppu']) < 1e-8
                                          for r in datasets['daily']),
    }
    if not all(checks.values()):
        raise RuntimeError(checks)
    meta = dict(settings, start=str(START), cutoff=cutoff, counts=counts,
                synthetic=True, model='iceberg-behaviour', database_bytes=size)
    payload = json.dumps(dict(meta=meta, checks=checks, **datasets), ensure_ascii=False, default=encode)
    template = (ROOT / 'web' / 'dashboard.html').read_text(encoding='utf-8')

    OUTPUT.mkdir(exist_ok=True, parents=True)
    for key, name in [('daily','daily_metrics'), ('retention','retention'),
                      ('cohorts','cohort_monetization'), ('fixed_churn','fixed_age_churn')]:
        rows = datasets[key]
        if rows:
            with (OUTPUT / (name + '.csv')).open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    (OUTPUT / 'snapshot.json').write_text(payload, encoding='utf-8')
    (OUTPUT / 'index.html').write_text(template.replace('__SNAPSHOT__', payload), encoding='utf-8')
    (OUTPUT / 'validation.json').write_text(json.dumps(checks, indent=2), encoding='utf-8')
    print(json.dumps(meta, ensure_ascii=False, indent=2))


def main():
    settings = {'users': int(os.environ.get('LAKE_USERS', '100000')),
                'days': int(os.environ.get('LAKE_DAYS', '120')),
                'seed': int(os.environ.get('LAKE_SEED', '42')),
                'target_bytes': int(float(os.environ.get('TARGET_GB', '0')) * 10**9) or
                                int(float(os.environ.get('TARGET_GIB', '0')) * GIB)}
    if settings['users'] < 200 or settings['days'] < 31 or settings['target_bytes'] < 0:
        raise ValueError('Use at least 200 users, 31 days and a nonnegative TARGET_GIB')
    cutoff = f"{START + timedelta(days=settings['days'])} 00:00:00"

    def sql(name):
        return (ROOT / 'iceberg' / 'sql' / name).read_text(encoding='utf-8').replace('${cutoff}', f"TIMESTAMP '{cutoff}'")

    import time

    for attempt in range(60):
        try:
            with urlopen('http://iceberg-rest:8181/v1/config', timeout=2) as response:
                response.read()
            break
        except OSError:
            if attempt == 59:
                raise
            time.sleep(2)
    spark = SparkSession.builder.appName('Shooter Iceberg lake').getOrCreate()
    spark.sparkContext.setLogLevel('WARN')
    try:
        for statement in sql('01_schema.sql').split(';'):
            if statement.strip():
                spark.sql(statement)
        if settings['target_bytes']:
            spark.sql("ALTER TABLE lake.shooter.fact_events SET TBLPROPERTIES ('write.parquet.compression-codec'='uncompressed')")
        OUTPUT.mkdir(exist_ok=True, parents=True)
        marker = OUTPUT / 'shooter-settings.json'
        facts_settings = {key: settings[key] for key in ('users', 'days', 'seed')}
        if marker.exists():
            if json.loads(marker.read_text()) != facts_settings:
                raise ValueError('The warehouse already has different data settings. Use a separate Compose project.')
            if spark.table('lake.shooter.dim_users').count() != facts_settings['users']:
                raise RuntimeError('Catalog and saved generation settings disagree')
        else:
            load_facts(spark, settings)
            spark.sql('INSERT OVERWRITE lake.shooter.agg_user_daily ' + sql('02_mart.sql'))
            pending = marker.with_suffix('.tmp')
            pending.write_text(json.dumps(facts_settings), encoding='utf-8')
            pending.replace(marker)
        snapshots = len(table_state('fact_events')['metadata'].get('snapshots', []))
        size = data_bytes()
        while snapshots == 0 or size < settings['target_bytes']:
            if snapshots >= EVENT_INTERVAL:
                raise RuntimeError('Target exceeds available one-second telemetry. Use more users or days.')
            print(f'Writing telemetry phase {snapshots}, current data files {size/GIB:.2f} GiB')
            gap = settings['target_bytes'] - size
            # A final short batch avoids writing another full period for a small shortfall.
            since = START + timedelta(days=settings['days'] - 23) if snapshots >= 2 and 0 < gap <= GIB else None
            append_events(spark, snapshots, since)
            snapshots += 1
            size = data_bytes()
        export(spark, sql, settings, cutoff, size)
        catalog = {}
        for qualified in TABLES:
            name = qualified.split('.')[-1]
            with urlopen(f'http://iceberg-rest:8181/v1/namespaces/shooter/tables/{name}', timeout=10) as response:
                catalog[name] = json.load(response)['metadata-location']
        (OUTPUT.parent / 'catalog.json').write_text(json.dumps(catalog, indent=2) + '\n', encoding='utf-8')
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
