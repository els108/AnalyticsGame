"""Seeded individual behaviour; telemetry density alone controls database size."""
import json
import math
import random
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from pipeline import ROOT, SQL, build_mart, stamp

MODEL='behaviour-v2'
START=date(2026,6,1)


def player_model(users,days,seed):
    rng=random.Random(seed)
    records,people=[],[]
    regdays=days
    weights=[1+.6*math.exp(-((d-regdays*.55)/9)**2) for d in range(regdays)]
    for uid in range(1,users+1):
        regday=rng.choices(range(regdays),weights=weights)[0]
        platform=rng.choices(['pc','ps','xbox','mobile'],[48,22,17,13])[0]
        source=rng.choices(['organic','ads','referral'],[48,40,12])[0]
        affinity=rng.betavariate(2,3)
        lifetime=rng.choices([5,22,85],[65,28,7])[0]
        churn=max(1,int(rng.expovariate(1/lifetime)))
        payer=rng.random()<(.08+affinity*.15)
        registered=datetime.combine(START+timedelta(days=regday),datetime.min.time())
        registered+=timedelta(hours=rng.randrange(7),minutes=rng.randrange(60))
        country=rng.choices(['RU','US','DE','BR','TR'],[28,25,18,17,12])[0]
        records.append((uid,stamp(registered),platform,country,source,
                        'campaign_'+str(rng.randrange(5)) if source=='ads' else None,
                        int(rng.random()<.004),int(rng.random()<.002)))
        people.append(dict(uid=uid,regday=regday,platform=platform,affinity=affinity,
            churn=churn,payer=payer,spend=rng.lognormvariate(1.7,.8),
            region='na' if country in ('US','BR') else 'eu',rating=max(300,int(rng.gauss(1300,350)))))
    return records,people


def day_facts(day,people,seed,sid=0,mid=0):
    rng=random.Random(seed+day*104729)
    dt=START+timedelta(days=day)
    facts={t:[] for t in ('fact_sessions','fact_matches','fact_match_players','fact_payments')}
    rounds=[[],[],[]]
    weekend=1.12 if dt.weekday()>=5 else .96
    season=1+.06*math.sin(day/6)+(.08 if 60<=day<75 else 0)
    for p in people:
        age=day-p['regday']
        if age<0: continue
        probability=.90 if age==0 else ((.20+.50*p['affinity'])*weekend*season
                     if age<=p['churn'] else .006*weekend)
        if rng.random()>=min(.96,probability): continue
        count=rng.choices([1,2,3],[.77-.18*p['affinity'],.19+.13*p['affinity'],.04+.05*p['affinity']])[0]
        for sn in range(count):
            sid+=1
            began=datetime.combine(dt,datetime.min.time())+timedelta(hours=8+sn*5,
                        minutes=rng.randrange(21),seconds=rng.randrange(60))
            duration=int(max(180,min(10800,rng.lognormvariate(math.log(1050+1400*p['affinity']),.72))))
            duration=int(duration*(1.08 if dt.weekday()>=5 else 1))
            ended=began+timedelta(seconds=duration)
            session=dict(id=f's{sid:012d}',person=p,start=began,end=ended)
            rounds[sn].append(session)
            facts['fact_sessions'].append((session['id'],p['uid'],stamp(began),stamp(ended),p['platform'],
                                           '1.3.0' if day<60 else '1.4.0'))
            if p['payer'] and rng.random()<(.07+.09*p['affinity']):
                paid=began+timedelta(seconds=rng.randrange(30,duration))
                amount=round(max(.99,min(199.99,p['spend']*rng.lognormvariate(0,.45))),2)
                refund=rng.random()<.045
                facts['fact_payments'].append((f'p{sid:012d}',p['uid'],stamp(paid),amount,
                    rng.choice(['skin','coins','battle_pass']),int(refund),
                    stamp(paid+timedelta(days=rng.randrange(1,15))) if refund else None))
    for sn,sessions in enumerate(rounds):
        for game in range(5):
            began=datetime.combine(dt,datetime.min.time())+timedelta(hours=8+sn*5,minutes=25+game*15)
            ended=began+timedelta(minutes=9+rng.randrange(4))
            for region in ('eu','na'):
                eligible=[s for s in sessions if s['person']['region']==region and s['end']>=ended]
                rng.shuffle(eligible)
                for off in range(0,len(eligible)-9,10):
                    group=eligible[off:off+10]; mid+=1
                    match_id=f'm{mid:012d}'
                    mode=rng.choices(['ranked','casual'],[.6,.4])[0]
                    facts['fact_matches'].append((match_id,mode,rng.choice(['citadel','depot','docks']),
                                                  region,stamp(began),stamp(ended)))
                    winner=rng.randrange(2)
                    kills=[max(0,int(rng.gauss(9 if i//5==winner else 6,3))) for i in range(10)]
                    deaths=[0]*10
                    for i,k in enumerate(kills):
                        opponents=range(5,10) if i<5 else range(0,5)
                        for _ in range(k): deaths[rng.choice(opponents)]+=1
                    for i,s in enumerate(group):
                        p=s['person']
                        facts['fact_match_players'].append((match_id,p['uid'],stamp(began),mode,kills[i],
                            deaths[i],rng.randrange(10),kills[i]*rng.randrange(95,150)+rng.randrange(200),
                            int(i//5==winner),max(3,int(rng.gauss(28 if weekend>1 else 40,13))),
                            int(rng.random()<.025),p['rating']))
    return facts,sid,mid


def checkpoint(path,state):
    temporary=path.with_suffix('.state.tmp')
    temporary.write_text(json.dumps(state),encoding='utf-8')
    temporary.replace(path.with_suffix('.state.json'))


def generate(path,target_gib=8,batch=5000,resume=False,users=100000,days=120,seed=42):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not resume: raise FileExistsError(f'{path} exists; use --resume or another --output')
    if resume:
        state=json.loads(path.with_suffix('.state.json').read_text())
        if state['model']!=MODEL or state.get('registration_days')!=days or (state['users'],state['days'],state['seed'])!=(users,days,seed):
            raise ValueError('Model parameters differ from checkpoint')
    else:
        state=dict(model=MODEL,users=users,days=days,registration_days=days,seed=seed,day=0,sid=0,mid=0,
                   phase=0,last_event_session='',interval=None)
    started=time.monotonic()
    db=sqlite3.connect(path)
    db.execute('PRAGMA journal_mode=TRUNCATE'); db.execute('PRAGMA synchronous=NORMAL')
    db.execute('PRAGMA cache_size=-131072'); db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA foreign_keys=ON')
    if not resume: db.executescript((SQL/'01_schema.sql').read_text(encoding='utf-8'))
    records,people=player_model(users,days,seed)
    if not resume:
        with db:
            db.executemany('INSERT INTO dim_users VALUES (?,?,?,?,?,?,?,?)',records)
            db.executemany('INSERT INTO dim_calendar VALUES (?)',
                          [((START+timedelta(days=d)).isoformat(),) for d in range(days)])
        checkpoint(path,state)
    for day in range(state['day'],days):
        facts,sid,mid=day_facts(day,people,seed,state['sid'],state['mid'])
        with db:
            for table,rows in facts.items():
                if rows:
                    db.executemany(f'INSERT OR IGNORE INTO {table} VALUES ({",".join("?" for _ in rows[0])})',rows)
        state.update(day=day+1,sid=sid,mid=mid); checkpoint(path,state)
        if day%10==0 or day==days-1:
            print(f'Behaviour: day {day+1}/{days}, sessions={sid:,}, matches={mid:,}',flush=True)
    target=int(target_gib*1024**3)
    def used():
        return (db.execute('PRAGMA page_count').fetchone()[0]-db.execute('PRAGMA freelist_count').fetchone()[0])*db.execute('PRAGMA page_size').fetchone()[0]
    seconds=db.execute('SELECT sum(round((julianday(ended_at)-julianday(started_at))*86400)) FROM fact_sessions').fetchone()[0]
    if state['interval'] is None:
        budget=max(1,(target-used())/340)
        state['interval']=max(15,min(120,int(math.ceil(seconds/budget))))
        checkpoint(path,state)
    db.executescript('''CREATE TEMP TABLE numbers(n INTEGER PRIMARY KEY);
      WITH RECURSIVE seq(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM seq WHERE n<9999)
      INSERT INTO numbers SELECT n FROM seq;
      CREATE TEMP TABLE session_batch AS SELECT s.*,0 seconds,0 sid FROM fact_sessions s WHERE 0;''')
    # Cover every session before checking the size threshold. Additional passes add
    # intermediate telemetry ticks, never extra visits, matches or purchases.
    while True:
        phase=state['phase']; interval=state['interval']
        if phase>0 and used()>=target: break
        tick_offset=0 if phase==0 else interval/(phase+1)
        while True:
            with db:
                db.execute('DELETE FROM session_batch')
                db.execute('''INSERT INTO session_batch SELECT s.*,
                  cast(round((julianday(ended_at)-julianday(started_at))*86400) AS INTEGER),
                  cast(substr(session_id,2) AS INTEGER) FROM fact_sessions s
                  WHERE session_id>? ORDER BY session_id LIMIT ?''',(state['last_event_session'],batch))
                last=db.execute('SELECT max(session_id) FROM session_batch').fetchone()[0]
                if last is None: break
                db.execute('''INSERT OR IGNORE INTO fact_events
                  SELECT printf('e%03d_%012d_%04d',:phase,sid,n),
                    datetime(started_at,'+'||cast(n*:interval+:offset AS INTEGER)||' seconds'),user_id,session_id,
                    CASE (sid+n*7)%10 WHEN 0 THEN 'weapon_fired' WHEN 1 THEN 'damage_dealt'
                    WHEN 2 THEN 'ability_used' WHEN 3 THEN 'performance_tick' ELSE 'position_tick' END,
                    app_version,platform,
                    json_object('sequence',:phase*10000+n,'server_tick',sid*10000+n,
                      'x',round(((sid*71+n*13)%100000)/100.0,2),'y',round(((sid*37+n*17)%100000)/100.0,2),
                      'z',round(((sid*19+n*7)%4000)/100.0,2),'yaw',(sid+n*17)%360,
                      'speed',round(((sid+n)%800)/100.0,2),
                      'weapon',CASE sid%3 WHEN 0 THEN 'assault_rifle' WHEN 1 THEN 'sniper' ELSE 'smg' END,
                      'health',100-(sid+n)%80,'armor',(sid+n)%100,'fps',45+(sid*3+n)%160,
                      'latency_ms',10+(sid+n)%120,'damage',CASE WHEN (sid+n*7)%10=1 THEN 10+(sid+n)%90 ELSE 0 END,
                      'ammo',30-n%30,'client_input',CASE n%3 WHEN 0 THEN 'move' WHEN 1 THEN 'aim' ELSE 'idle' END)
                  FROM session_batch JOIN numbers
                    ON n < cast((seconds-:offset+:interval-1)/:interval AS INTEGER)
                  WHERE n*:interval+:offset<seconds''',
                  dict(phase=phase,interval=interval,offset=tick_offset))
            state['last_event_session']=last; checkpoint(path,state)
            print(f'Telemetry: {used()/1024**3:.3f}/{target_gib:g} GiB, phase={phase}, session={last}, '
                  f'elapsed={time.monotonic()-started:.0f}s',flush=True)
            if phase>0 and used()>=target: break
        state.update(phase=phase+1,last_event_session=''); checkpoint(path,state)
        if used()>=target: break
    cutoff=stamp(datetime.combine(START+timedelta(days=days),datetime.min.time()))
    print('Building daily mart...',flush=True); build_mart(db,cutoff)
    print('Checking SQLite integrity...',flush=True); quick=db.execute('PRAGMA quick_check').fetchall()
    print('Checking foreign keys...',flush=True); foreign=db.execute('PRAGMA foreign_key_check').fetchmany(10)
    counts={t:db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in
            ['dim_users','fact_sessions','fact_events','fact_matches','fact_match_players',
             'fact_payments','agg_user_daily','dim_calendar']}
    report=dict(database=str(path.resolve()),synthetic=True,model=MODEL,seed=seed,cutoff=cutoff,
        file_bytes=path.stat().st_size,used_bytes=used(),target_bytes=target,quick_check=quick,
        foreign_key_errors=foreign,rows=counts,elapsed_seconds=round(time.monotonic()-started,1),
        telemetry_interval_seconds=state['interval'],observation_days=days)
    db.close()
    if quick!=[('ok',)] or foreign or report['used_bytes']<target: raise RuntimeError(report)
    (ROOT/'results'/'large_database.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)
