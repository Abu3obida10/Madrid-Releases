import json,os,sys,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,HERE)
from p3 import filgoal
import window
dates=window.dates()
rows=[]; meta=[]; failed=[]
for d in dates:
    try:
        r=filgoal(d)
        if not r['matches']:
            raise RuntimeError('0 fixtures parsed')
        meta.append(dict(date=d,read_at_utc=r['read_at_utc'],n=len(r['matches'])))
        for m in r['matches']:
            m['date']=d
            # normalize utc from kickoff_cairo
            ko=m.get('kickoff_cairo')
            if ko:
                try:
                    dd,tt=[x.strip() for x in ko.split('-',1)][0],ko
                    # format "04-12-2026 - 21:45"
                    day,mon,yr=ko.split(' ')[0].split('-'); hh,mm=ko.split(' ')[-1].split(':')
                    u=dt.datetime(int(yr),int(mon),int(day),int(hh),int(mm))-dt.timedelta(hours=2)
                    m['utc']=u.strftime('%Y-%m-%dT%H:%M:%SZ')
                except Exception as e:
                    m['utc']=None
            rows.append(m)
    except Exception as e:
        failed.append(dict(date=d,error=repr(e)))
        meta.append(dict(date=d,error=repr(e)))
if failed or len(rows) < 20:
    # nothing is written: cycle_all keeps fg_all2.json as the last good copy and says the source failed
    print(json.dumps(meta,ensure_ascii=False))
    print('FILGOAL FAILED', len(failed), 'dates failed, rows', len(rows))
    raise SystemExit(1)
json.dump(rows,open(os.path.join(HERE,'fg_new.json'),'w'),ensure_ascii=False,indent=1)
print(json.dumps(meta,ensure_ascii=False))
print('rows',len(rows))
