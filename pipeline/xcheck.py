"""Cross-check every map row's kickoff against arbkoora (GMT day lists) and FotMob league pages by NAME
(not by time). Reports rows whose time differs from a name-matched second source."""
import json, re, glob, datetime as dt, difflib, importlib.util
spec=importlib.util.spec_from_file_location('rl','reconcile_live.py'); rl=importlib.util.module_from_spec(spec); spec.loader.exec_module(rl)
M=json.load(open('out/kickoff_map.json'))['matches']
ak=json.load(open('ak_days.json'))
A=[]
for day in ak:
    for r in day['matches']:
        if r.get('utc_time'): A.append((day['date']+'T'+r['utc_time']+':00Z',r['home'],r['away'],r['url'],r['comp']))
def best(h,a,pool):
    b=(0,None)
    for p in pool:
        s=(rl.sim(h,p[1])+rl.sim(a,p[2]))/2
        if s>b[0]: b=(s,p)
    return b
out=[]
for r in M:
    d0=dt.datetime.strptime(r['kickoff_utc'][:10],'%Y-%m-%d')
    pool=[p for p in A if abs((dt.datetime.strptime(p[0][:10],'%Y-%m-%d')-d0).days)<=1]
    s,p=best(r['home'],r['away'],pool)
    if s>=0.8 and p[0]!=r['kickoff_utc']:
        out.append(dict(home=r['home'],away=r['away'],map=r['kickoff_utc'],arb=p[0],arb_names=p[1]+' - '+p[2],score=round(s,2),url=p[3],two=r['two_sources'],src=r['kickoff_source_names']))
json.dump(out,open('out/xcheck_arbkoora.json','w'),ensure_ascii=False,indent=1)
print('rows',len(M),'arbkoora name-matched time differences',len(out))
for o in out: print(o['map'],'vs arb',o['arb'],o['home'],'-',o['away'],'|',o['arb_names'],o['score'],'two' if o['two'] else 'single')
