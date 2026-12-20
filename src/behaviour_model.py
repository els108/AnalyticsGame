"""Seeded individual behaviour; telemetry density alone controls database size."""
import json
import math
import random
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path


def stamp(value):
    return value.isoformat(sep=' ', timespec='seconds')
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
