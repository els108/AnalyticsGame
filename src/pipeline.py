"""Deterministic, dependency-free demo warehouse and exports (Python 3.12+)."""
import argparse
import csv
import json
import math
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / 'sql'
TABLES = ['dim_users', 'fact_sessions', 'fact_events', 'fact_matches',
          'fact_match_players', 'fact_payments', 'dim_calendar']


def stamp(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def generate(start='2026-09-01', days=90, users=1500, seed=42):
    rng = random.Random(seed)
    first = date.fromisoformat(start)
    cutoff = datetime.combine(first + timedelta(days=days), datetime.min.time())
    rows = {name: [] for name in TABLES}
    players = []
    for uid in range(1, users + 1):
        regday = rng.randrange(days)
        platform = rng.choices(['pc', 'ps', 'xbox', 'mobile'], [5, 2, 2, 1])[0]
        source = rng.choices(['organic', 'ads', 'referral'], [5, 4, 1])[0]
        reg = datetime.combine(first + timedelta(days=regday), datetime.min.time())
        reg += timedelta(hours=8, minutes=rng.randrange(240))
        bot, test = int(uid % 97 == 0), int(uid % 113 == 0)
        rows['dim_users'].append((uid, stamp(reg), platform,
                                 rng.choice(['RU', 'US', 'DE', 'BR', 'TR']), source,
                                 'campaign_' + str(uid % 4) if source == 'ads' else None,
                                 bot, test))
        players.append((uid, regday, platform, rng.random(), rng.random() < .16))
    for day in range(days):
        dt = first + timedelta(days=day)
        rows['dim_calendar'].append((dt.isoformat(),))
        active = []
        for uid, regday, platform, affinity, payer in players:
            age = day - regday
            if age < 0:
                continue
            chance = (.88 if age == 0 else .035 + (.55 + affinity * .3) * math.exp(-age / 9))
            chance *= 1.10 if dt.weekday() >= 5 else 1
            if rng.random() >= chance:
                continue
            active.append(uid)
            base = datetime.combine(dt, datetime.min.time()) + timedelta(hours=12)
            for sn in range(rng.choices([1, 2, 3], [7, 2, 1])[0]):
                began = base + timedelta(hours=4 * sn)
                ended = began + timedelta(minutes=rng.randint(35, 100))
                sid = f's{day}_{uid}_{sn}'
                # Some sessions remain open; the mart clips them at the snapshot cutoff.
                open_session = day == days - 1 and sn == 0 and uid % 71 == 0
                rows['fact_sessions'].append((sid, uid, stamp(began),
                                              None if open_session else stamp(ended), platform, '1.4.0'))
                event = (f'e{day}_{uid}_{sn}', stamp(began), uid, sid,
                         'tutorial_step' if age == 0 else 'shop_open', '1.4.0',
                         platform, json.dumps({'step': '1'} if age == 0 else {}))
                rows['fact_events'].append(event)
                if uid % 23 == 0:
                    rows['fact_events'].append(event)  # Simulate event retransmission.
            if payer and rng.random() < .22:
                paid = base + timedelta(minutes=10)
                refund = rng.random() < .08
                refunded = paid + timedelta(days=rng.randint(1, 14)) if refund else None
                # Include known future refunds to exercise point-in-time computation.
                rows['fact_payments'].append((f'p{day}_{uid}', uid, stamp(paid),
                                              rng.choice([2.99, 4.99, 9.99, 19.99, 49.99]),
                                              rng.choice(['battle_pass', 'skin', 'coins']),
                                              int(refund), stamp(refunded) if refunded else None))
        rng.shuffle(active)
        for offset in range(0, len(active), 10):
            group = active[offset:offset + 10]
            if len(group) < 2:
                continue
            for game in range(2):
                mid = f'm{day}_{offset}_{game}'
                began = datetime.combine(dt, datetime.min.time()) + timedelta(hours=12, minutes=5 + game * 15)
                mode = rng.choice(['ranked', 'casual', 'deathmatch'])
                rows['fact_matches'].append((mid, mode, rng.choice(['depot', 'citadel', 'docks']),
                                             rng.choice(['eu', 'na', 'asia']), stamp(began),
                                             stamp(began + timedelta(minutes=8))))
                for pos, uid in enumerate(group):
                    kills = rng.randint(0, 24)
                    rows['fact_match_players'].append((mid, uid, stamp(began), mode,
                                                       kills, rng.randint(0, 20), rng.randint(0, 12),
                                                       kills * 110, int(pos < len(group) // 2),
                                                       rng.randint(5, 150), int(rng.random() < .04),
                                                       rng.randint(600, 2400)))
    return rows, stamp(cutoff)


def load(conn, rows):
    conn.executescript((SQL / '01_schema.sql').read_text(encoding='utf-8'))
    for name in TABLES:
        values = rows[name]
        if name == 'fact_events':
            unique = {}
            for row in values:
                if row[0] in unique and unique[row[0]] != row:
                    raise ValueError(f'Conflicting event_id: {row[0]}')
                unique[row[0]] = row
            values = list(unique.values())
        if values:
            conn.executemany(f'INSERT INTO {name} VALUES ({",".join("?" for _ in values[0])})', values)
    conn.commit()


def build_mart(conn, cutoff):
    statements = (SQL / '02_mart.sql').read_text(encoding='utf-8').split(';')
    with conn:
        for statement in statements:
            if statement.strip():
                conn.execute(statement, {'cutoff': cutoff})


def query(conn, file, cutoff):
    cur = conn.execute((SQL / file).read_text(encoding='utf-8'), {'cutoff': cutoff})
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def checks(conn, daily, retention, cohorts, cutoff):
    def scalar(sql, params=()):
        return conn.execute(sql, params).fetchone()[0]

    checks = {}
    checks['foreign_keys'] = not conn.execute('PRAGMA foreign_key_check').fetchall()
    checks['eight_tables'] = scalar("SELECT count(*) FROM sqlite_master WHERE type='table'") == 8
    checks['exclude_bots_tests'] = scalar('SELECT count(*) FROM agg_user_daily a JOIN dim_users u USING(user_id) WHERE u.is_bot OR u.is_test') == 0
    checks['no_activity_before_registration'] = scalar('SELECT count(*) FROM agg_user_daily a JOIN dim_users u USING(user_id) WHERE a.dt<date(u.registered_at)') == 0
    checks['payments_have_activity'] = scalar('''SELECT count(*) FROM fact_payments p JOIN dim_users u USING(user_id)
      LEFT JOIN agg_user_daily a ON a.user_id=p.user_id AND a.dt=date(p.paid_at)
      WHERE NOT u.is_bot AND NOT u.is_test AND p.paid_at<? AND a.user_id IS NULL''', (cutoff,)) == 0
    checks['matches_have_activity'] = scalar('''SELECT count(*) FROM fact_match_players p JOIN dim_users u USING(user_id)
      LEFT JOIN agg_user_daily a ON a.user_id=p.user_id AND a.dt=date(p.match_started_at)
      WHERE NOT u.is_bot AND NOT u.is_test AND p.match_started_at<? AND a.user_id IS NULL''', (cutoff,)) == 0
    checks['match_copies_consistent'] = scalar('''SELECT count(*) FROM fact_match_players p JOIN fact_matches m USING(match_id)
      WHERE p.match_started_at<>m.started_at OR p.mode<>m.mode''') == 0
    raw_revenue = scalar('''SELECT coalesce(sum(amount_usd),0) FROM fact_payments p JOIN dim_users u USING(user_id)
      WHERE NOT u.is_bot AND NOT u.is_test AND paid_at<? AND NOT(is_refunded AND refunded_at<?)''', (cutoff, cutoff))
    checks['revenue_reconciles'] = abs(raw_revenue - sum(r['revenue'] for r in daily)) < .00001
    checks['calendar_complete'] = len(daily) == scalar('SELECT count(*) FROM dim_calendar WHERE dt<date(?)', (cutoff,))
    checks['audience_order'] = all(0 <= r['dau'] <= r['wau'] <= r['mau'] for r in daily)
    checks['monetization_identity'] = all(r['arppu'] is None or abs(r['arpdau'] - r['paying_share'] * r['arppu']) < 1e-9 for r in daily)
    checks['engagement_identity'] = all(r['sessions_per_dau'] is None or abs(r['playtime_per_dau_sec'] - r['sessions_per_dau'] * r['avg_session_length_sec']) < 1e-7 for r in daily)
    checks['retention_bounds'] = all(r['classic_retention'] is None or 0 <= r['classic_retention'] <= r['rolling_retention'] <= 1 for r in retention)
    checks['ltv_identity'] = all(r['arppu'] is None or abs(r['ltv'] - r['conversion'] * r['arppu']) < 1e-9 for r in cohorts)
    checks['null_immature_retention'] = all((r['classic_retention'] is None) == (date.fromisoformat(r['cohort']) + timedelta(days=r['n']) >= date.fromisoformat(cutoff[:10])) for r in retention)
    checks['null_immature_ltv'] = all((r['ltv'] is None) == (date.fromisoformat(r['cohort']) + timedelta(days=r['n']) > date.fromisoformat(cutoff[:10])) for r in cohorts)
    return checks


def export(conn, cutoff, args, duplicates):
    result = ROOT / 'results'
    result.mkdir(exist_ok=True)
    daily = query(conn, '03_daily_metrics.sql', cutoff)
    retention = query(conn, '04_retention.sql', cutoff)
    cohorts = query(conn, '05_cohort_monetization.sql', cutoff)
    fixed_churn = query(conn, '06_fixed_age_churn.sql', cutoff)
    validation = checks(conn, daily, retention, cohorts, cutoff)
    behaviour = None
    if getattr(args, 'model', None) == 'behaviour-v2':
        weighted = {}
        for n in (1,3,7,14,30):
            observed = [r for r in retention if r['n']==n and r['classic_retention'] is not None]
            weighted[n] = sum(r['classic_retention']*r['cohort_size'] for r in observed)/sum(r['cohort_size'] for r in observed)
        variation = {}
        for key in ('sessions_per_dau','avg_session_length_sec','playtime_per_dau_sec','matches_per_dau'):
            values = [r[key] for r in daily if r[key] is not None]
            variation[key] = {'min':min(values),'max':max(values),'distinct_days':len(set(values))}
        validation['model_retention_not_weekly_100_percent'] = 0 < weighted[30] < weighted[7] < weighted[1] < .8
        validation['model_retention_on_intermediate_days'] = 0 < weighted[3] < .8 and 0 < weighted[14] < .8
        validation['model_engagement_varies'] = all(v['max']-v['min']>1e-4 and v['distinct_days']>10 for v in variation.values())
        distributions = {key:dict(conn.execute(f'SELECT {key},count(*) FROM agg_user_daily GROUP BY {key}'))
                         for key in ('sessions_cnt','matches_cnt')}
        validation['model_individual_engagement_varies'] = len(distributions['sessions_cnt'])>=3 and len(distributions['matches_cnt'])>=5
        behaviour = {'model':args.model,'weighted_classic_retention':weighted,
                     'daily_engagement_ranges':variation,'player_day_distributions':distributions,
                     'checks':{k:v for k,v in validation.items() if k.startswith('model_')}}
    if not all(validation.values()):
        raise RuntimeError(f'Validation failed: {validation}')
    if behaviour:
        (result/'behaviour_validation.json').write_text(json.dumps(behaviour,ensure_ascii=False,indent=2),encoding='utf-8')
    for name, records in [('daily_metrics', daily), ('retention', retention), ('cohort_monetization', cohorts), ('fixed_age_churn', fixed_churn)]:
        with (result / f'{name}.csv').open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]) if records else [])
            writer.writeheader()
            writer.writerows(records)
    histogram = [dict(dt=r[0], bucket=r[1], users=r[2]) for r in conn.execute('''
        SELECT dt, min(cast(playtime_sec/1800 AS INTEGER),8) bucket,count(*)
        FROM agg_user_daily GROUP BY 1,2 ORDER BY 1,2''')]
    counts = {name: conn.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
              for name in TABLES + ['agg_user_daily']}
    db_path = conn.execute('PRAGMA database_list').fetchone()[2]
    payload = {'meta': {'start': args.start, 'cutoff': cutoff, 'seed': args.seed,
                        'users': args.users, 'days': args.days, 'counts': counts,
                        'synthetic': True, 'model':getattr(args,'model','demo-v1'),
                        'database_bytes': Path(db_path).stat().st_size if db_path else 0,
                        'duplicates_removed': duplicates},
               'daily': daily, 'retention': retention, 'cohorts': cohorts,
               'histogram': histogram, 'checks': validation, 'fixed_churn': fixed_churn}
    (result / 'snapshot.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    (result / 'validation.json').write_text(json.dumps(validation, indent=2), encoding='utf-8')
    html = (ROOT / 'web' / 'dashboard.html').read_text(encoding='utf-8')
    (result / 'index.html').write_text(html.replace('__SNAPSHOT__', json.dumps(payload, ensure_ascii=False)), encoding='utf-8')
    (result / 'run_summary.txt').write_text(
        f'Seed: {args.seed}\nUTC snapshot cutoff (exclusive): {cutoff}\n'
        + '\n'.join(f'{k}: {v}' for k, v in counts.items())
        + f'\nDuplicate events removed: {duplicates}\nChecks: {sum(validation.values())}/{len(validation)} PASS\n', encoding='utf-8')
    print((result / 'run_summary.txt').read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', default='2026-09-01')
    parser.add_argument('--days', type=int, default=90)
    parser.add_argument('--users', type=int, default=1500)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--database', type=Path, help='Use an existing SQLite warehouse instead of generating demo data')
    parser.add_argument('--reuse-mart', action='store_true', help='Use the already built daily mart without modifying the database')
    args = parser.parse_args()
    args.model = 'demo-v1'
    if args.days < 1 or args.users < 1:
        parser.error('days and users must be positive')
    if args.database:
        if not args.database.is_file():
            parser.error('database does not exist')
        conn = sqlite3.connect(args.database)
        try:
            args.seed = None  # Existing warehouse is not generated with the small-demo seed.
            args.start, final_day = conn.execute('SELECT min(date(started_at)),max(date(started_at)) FROM fact_sessions').fetchone()
            state_path = args.database.with_suffix('.state.json')
            if state_path.exists():
                state = json.loads(state_path.read_text())
                args.model, args.seed = state.get('model'), state.get('seed')
                if args.model=='behaviour-v2':
                    args.start, final_day = conn.execute('SELECT min(dt),max(dt) FROM dim_calendar').fetchone()
            args.days = (date.fromisoformat(final_day)-date.fromisoformat(args.start)).days+1
            args.users = conn.execute('SELECT count(*) FROM dim_users').fetchone()[0]
            cutoff = stamp(datetime.combine(date.fromisoformat(final_day)+timedelta(days=1), datetime.min.time()))
            if not args.reuse_mart:
                build_mart(conn, cutoff)
            export(conn, cutoff, args, duplicates=0)
        finally:
            conn.close()
        return
    rows, cutoff = generate(args.start, args.days, args.users, args.seed)
    data = ROOT / 'data'
    data.mkdir(exist_ok=True)
    # Build separately, then atomically replace the previous complete database.
    staged = data / 'warehouse.build.sqlite'
    if staged.exists():
        staged.unlink()
    conn = sqlite3.connect(staged)
    try:
        load(conn, rows)
        build_mart(conn, cutoff)
        duplicates = len(rows['fact_events']) - conn.execute('SELECT count(*) FROM fact_events').fetchone()[0]
        export(conn, cutoff, args, duplicates)
    finally:
        conn.close()
    staged.replace(data / 'warehouse.sqlite')


if __name__ == '__main__':
    main()
