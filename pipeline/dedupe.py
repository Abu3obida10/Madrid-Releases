"""Post-merge duplicate collapse. Runs after build_merge.py, before reconcile_live/kickmap.
Join: same Cairo date, kickoff within 5 min, and both club names match after normalising
(diacritics/tatweel, alef/hamza, ة/ه, ى/ي, optional leading ال) or, failing that, a consonant
skeleton (vowel letters dropped, ج=غ, ق=ك, doubled letters collapsed) ratio >= 0.75 on BOTH sides.
Every pair that merges only after normalising is logged to out/dedupe_log.json."""
import json, re, difflib, datetime as dt
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
P='out/schedule_merge_dec4_7.json'
def base(s):
    s = ar.fold(s, form=None, letters=('\u0623\u0625\u0622\u0671\u0649\u0629',
                                         '\u0627\u0627\u0627\u0627\u064a\u0647'), keep='word',
                   lower='after')
    return ' '.join(w[2:] if w.startswith('ال') and len(w) > 4 else w for w in s.split())
def skel(s):
    s=base(s)
    s=re.sub(r'[اويء]','',s).replace('غ','ج').replace('ق','ك')
    s=re.sub(r'(.)\1+',r'\1',s)
    return s.replace(' ','')
def ratio(a,b):
    if not a or not b: return 0.0
    return difflib.SequenceMatcher(None,a,b).ratio()
def tm(r):
    try: return dt.datetime.strptime(r['kickoff_utc'][:16],'%Y-%m-%dT%H:%M')
    except Exception: return None
d=json.load(open(P)); ms=d['matches']
drop=set(); log=[]
for i in range(len(ms)):
    if i in drop: continue
    for j in range(i+1,len(ms)):
        if j in drop: continue
        a,b=ms[i],ms[j]
        if a['date_cairo']!=b['date_cairo']: continue
        ta,tb=tm(a),tm(b)
        if not ta or not tb or abs((ta-tb).total_seconds())>300: continue
        exact=base(a['home'])==base(b['home']) and base(a['away'])==base(b['away'])
        fuzzy=ratio(skel(a['home']),skel(b['home']))>=0.75 and ratio(skel(a['away']),skel(b['away']))>=0.75
        if not (exact or fuzzy): continue
        # keep the FilGoal-backed row; else the one with a channel; else first
        sc=lambda r:(bool(r.get('filgoal_url')),r.get('channel')!='غير معروف',bool(r.get('two_sources')))
        keep,lose=(i,j) if sc(a)>=sc(b) else (j,i)
        K,L=ms[keep],ms[lose]
        for s in L.get('kickoff_source_names') or []:
            if s not in K['kickoff_source_names']: K['kickoff_source_names'].append(s)
        if K.get('channel')=='غير معروف' and L.get('channel')!='غير معروف':
            for f in ('channel','channels','channel_source'): K[f]=L[f]
        log.append(dict(date=K['date_cairo'],kickoff_utc=K['kickoff_utc'],kept=K['home']+' - '+K['away'],
                        dropped=L['home']+' - '+L['away'],only_after_normalising=not exact,
                        rule='exact-normalised' if exact else 'consonant-skeleton'))
        drop.add(lose)
        if lose==i: break
d['matches']=[m for k,m in enumerate(ms) if k not in drop]
json.dump(d,open(P,'w'),ensure_ascii=False,indent=1)
json.dump(dict(generated_at=dt.datetime.utcnow().isoformat()+'Z',merged=len(log),pairs=log),open('out/dedupe_log.json','w'),ensure_ascii=False,indent=1)
print('DEDUPE merged',len(log),'rows now',len(d['matches']))
for l in log: print('  ',l['date'],l['kickoff_utc'],'kept',l['kept'],'| dropped',l['dropped'],'|',l['rule'])
