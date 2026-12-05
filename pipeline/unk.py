import json
d=json.load(open('out/schedule_merge_dec4_7.json'))
unk=[r for r in d['matches'] if r['channel']=='غير معروف']
lines=[]
for r in sorted(unk,key=lambda x:(x['date_cairo'],x['kickoff_utc'],x['comp'])):
    lines.append(f"{r['date_cairo']} {r['kickoff_cairo']} | {r['comp']} | {r['home']} - {r['away']} | {r['kickoff_utc']} | two_sources={r['two_sources']}")
open('out/no_channel_dec4_7.txt','w').write('\n'.join(lines)+'\n')
print('unknown rows',len(lines))
from collections import Counter
print('by date',Counter(r['date_cairo'] for r in unk))
print('by comp:')
for c,n in Counter(r['comp'] for r in unk).most_common(): print('  ',n,c)
