"""Generate >=8 GiB of relational shooter telemetry, in bounded SQL batches.

No padding, blobs, repeated dummy strings or external dependencies. Restart with
--resume after interruption. All times are UTC; synthetic, deterministic data.
"""
import argparse
import json
import sqlite3
import time
from pathlib import Path
from pipeline import ROOT, SQL, build_mart


def generate(path, target_gib=8, batch=5000, resume=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not resume:
        raise FileExistsError(f'{path} exists; use --resume or another --output')
    db = sqlite3.connect(path)
    db.execute('PRAGMA journal_mode=TRUNCATE')
    db.execute('PRAGMA synchronous=NORMAL')
    db.execute('PRAGMA cache_size=-131072')
    db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA foreign_keys=ON')
    if not resume:
        db.executescript((SQL / '01_schema.sql').read_text(encoding='utf-8'))
    db.executescript('''
      CREATE TEMP TABLE numbers(n INTEGER PRIMARY KEY);
      WITH RECURSIVE seq(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM seq WHERE n<9999)
      INSERT INTO numbers SELECT n FROM seq;
      CREATE TEMP TABLE batch_sessions(sid INTEGER, uid INTEGER, group_id INTEGER,
        day_offset INTEGER, began TEXT, ended TEXT, platform TEXT);
    ''')
    if not resume:
        with db:
            db.execute('''INSERT INTO dim_users
              SELECT a.n*10000+b.n+1,
                datetime('2026-06-01', '+'||(((a.n*10000+b.n)/10)%60)||' days','+8 hours'),
                CASE (a.n*10000+b.n)%4 WHEN 0 THEN 'pc' WHEN 1 THEN 'ps'
                  WHEN 2 THEN 'xbox' ELSE 'mobile' END,
                CASE b.n%5 WHEN 0 THEN 'RU' WHEN 1 THEN 'US' WHEN 2 THEN 'DE'
                  WHEN 3 THEN 'BR' ELSE 'TR' END,
                CASE b.n%3 WHEN 0 THEN 'organic' WHEN 1 THEN 'ads' ELSE 'referral' END,
                CASE WHEN b.n%3=1 THEN 'campaign_'||(b.n%7) END,
                (b.n%197=0),(b.n%499=0)
              FROM numbers a CROSS JOIN numbers b WHERE a.n<10''')
            db.execute('''INSERT INTO dim_calendar SELECT date('2026-06-01','+'||n||' days')
                          FROM numbers WHERE n<365''')
    last = db.execute('SELECT max(session_id) FROM fact_sessions').fetchone()[0]
    offset = int(last[1:]) if last else 0
    target = int(target_gib * 1024**3)
    began = time.monotonic()
    def used():
        return (db.execute('PRAGMA page_count').fetchone()[0] -
                db.execute('PRAGMA freelist_count').fetchone()[0]) * db.execute('PRAGMA page_size').fetchone()[0]
    while used() < target or offset == 0:
        count = min(batch, 10000)
        with db:
            db.execute('DELETE FROM batch_sessions')
            db.execute('''INSERT INTO batch_sessions
              SELECT sid,uid,g,dayoff,
                datetime('2026-06-01','+'||dayoff||' days','+'||(10+g%8)||' hours'),
                datetime('2026-06-01','+'||dayoff||' days','+'||(10+g%8)||' hours',
                  '+'||(1800+sid%3600)||' seconds'),
                CASE (uid-1)%4 WHEN 0 THEN 'pc' WHEN 1 THEN 'ps' WHEN 2 THEN 'xbox' ELSE 'mobile' END
              FROM (SELECT sid,((sid-1)%100000)+1 uid,(sid-1)/10 g,
                (((sid-1)%100000)/10)%60+((sid-1)/100000)*7 dayoff
                FROM (SELECT n+?+1 sid FROM numbers WHERE n<?))''', (offset,count))
            db.execute('''INSERT INTO fact_sessions
              SELECT printf('s%012d',sid),uid,began,ended,platform,
                CASE WHEN day_offset<45 THEN '1.3.0' ELSE '1.4.0' END FROM batch_sessions''')
            db.execute('''INSERT INTO fact_matches
              SELECT printf('m%012d_%d',group_id,n),
                CASE group_id%3 WHEN 0 THEN 'ranked' WHEN 1 THEN 'casual' ELSE 'deathmatch' END,
                CASE group_id%3 WHEN 0 THEN 'citadel' WHEN 1 THEN 'docks' ELSE 'depot' END,
                CASE group_id%3 WHEN 0 THEN 'eu' WHEN 1 THEN 'na' ELSE 'asia' END,
                datetime(began,'+'||(300+n*700)||' seconds'),
                datetime(began,'+'||(900+n*700)||' seconds')
              FROM batch_sessions CROSS JOIN numbers WHERE (sid-1)%10=0 AND n<2''')
            db.execute('''INSERT INTO fact_match_players
              SELECT m.match_id,s.uid,m.started_at,m.mode,
                CASE WHEN (sid-1)%10<5 THEN 10+group_id%5 ELSE 6+group_id%5 END,
                CASE WHEN (sid-1)%10<5 THEN 6+group_id%5 ELSE 10+group_id%5 END,
                sid%9,800+sid%1800,((sid-1)%10<5),5+sid%120,(sid%101=0),600+uid%1800
              FROM batch_sessions s JOIN fact_matches m
                ON m.match_id IN (printf('m%012d_0',group_id),printf('m%012d_1',group_id))''')
            db.execute('''INSERT INTO fact_payments
              SELECT printf('p%012d',sid),uid,datetime(began,'+600 seconds'),
                CASE sid%4 WHEN 0 THEN 4.99 WHEN 1 THEN 9.99 WHEN 2 THEN 19.99 ELSE 49.99 END,
                CASE sid%3 WHEN 0 THEN 'battle_pass' WHEN 1 THEN 'skin' ELSE 'coins' END,
                (sid%31=0),CASE WHEN sid%31=0 THEN datetime(began,'+3 days') END
              FROM batch_sessions WHERE uid%13=0 AND (sid/100000)%3=0''')
            db.execute('''INSERT INTO fact_events
              SELECT printf('e%012d_%02d',sid,n),datetime(began,'+'||(n*45)||' seconds'),
                uid,printf('s%012d',sid),
                CASE n%6 WHEN 0 THEN 'position_tick' WHEN 1 THEN 'weapon_fired'
                WHEN 2 THEN 'damage_dealt' WHEN 3 THEN 'ability_used'
                WHEN 4 THEN 'performance_tick' ELSE 'inventory_change' END,
                CASE WHEN day_offset<45 THEN '1.3.0' ELSE '1.4.0' END,platform,
                json_object('sequence',n,'match_id',printf('m%012d_%d',group_id,n%2),
                  'server_tick',sid*36+n,'x',round(((sid*71+n*13)%100000)/100.0,2),
                  'y',round(((sid*37+n*17)%100000)/100.0,2),
                  'z',round(((sid*19+n*7)%4000)/100.0,2),
                  'weapon',CASE sid%3 WHEN 0 THEN 'assault_rifle' WHEN 1 THEN 'sniper' ELSE 'smg' END,
                  'health',100-(sid+n)%80,'armor',(sid+n)%100,
                  'fps',45+(sid*3+n)%160,'latency_ms',10+(sid+n)%120,
                  'damage',CASE WHEN n%6=2 THEN 10+(sid+n)%90 ELSE 0 END,
                  'ammo',30-n%30,'region',CASE group_id%3 WHEN 0 THEN 'eu' WHEN 1 THEN 'na' ELSE 'asia' END)
              FROM batch_sessions CROSS JOIN numbers WHERE n<36''')
        offset += count
        size = used()
        print(f'{size/1024**3:.3f}/{target_gib:g} GiB | sessions={offset:,} | '
              f'events={offset*36:,} | elapsed={time.monotonic()-began:.0f}s',flush=True)
    print('Building daily mart...',flush=True)
    # Full generated history, rather than a hard-coded export cutoff.
    cutoff = db.execute("SELECT datetime(max(ended_at),'start of day','+1 day') FROM fact_sessions").fetchone()[0]
    build_mart(db, cutoff)
    db.commit()
    print('Checking database and foreign keys...',flush=True)
    quick = db.execute('PRAGMA quick_check').fetchall()
    foreign = db.execute('PRAGMA foreign_key_check').fetchmany(10)
    counts = {t:db.execute(f'SELECT count(*) FROM {t}').fetchone()[0]
              for t in ['dim_users','fact_sessions','fact_events','fact_matches',
                        'fact_match_players','fact_payments','agg_user_daily','dim_calendar']}
    report = {'database':str(path.resolve()),'synthetic':True,'cutoff':cutoff,
              'file_bytes':path.stat().st_size,'used_bytes':used(),
              'target_bytes':target,'quick_check':quick,'foreign_key_errors':foreign,
              'rows':counts,'elapsed_seconds':round(time.monotonic()-began,1)}
    db.close()
    (ROOT/'results'/'large_database.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if quick != [('ok',)] or foreign or report['used_bytes']<target:
        raise RuntimeError(report)
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default=str(ROOT/'data'/'shooter_8gb.sqlite'))
    parser.add_argument('--target-gib',type=float,default=8)
    parser.add_argument('--batch',type=int,default=5000)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    if args.target_gib<=0 or args.batch<10 or args.batch>10000 or args.batch%10:
        parser.error('target-gib must be positive; batch must be 10..10000 and divisible by 10')
    generate(args.output,args.target_gib,args.batch,args.resume)
