"""Review harness: check a claimed commentator page against the centre row.
Usage: python3 verify_commentators.py <claims.json>
claims.json: [{"match_key":..., "page_url":..., "claimed_commentator":..., "centre_commentator":...}]
Prints per row: same | different | no_commentator_announced | read_failed
"""
import json,re,html,os,hashlib,subprocess,time,sys,unicodedata,datetime

def norm(s):
    if not s: return ''
    s=unicodedata.normalize('NFKC',s)
    s=re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]','',s)
    s=s.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
    return re.sub(r'[^\w\u0621-\u064a]+','',s).lower()

def parse_page(path):
    h=open(path,encoding='utf-8',errors='replace').read()
    com=None
    m=re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>',h,flags=re.S)
    if m:
        com=html.unescape(re.sub(r'<[^>]+>','',m.group(1))).strip() or None
    return com

def main(path):
    claims=json.load(open(path))
    os.makedirs('/tmp/verify',exist_ok=True)
    out=[]
    for c in claims:
        url=c.get('page_url')
        f='/tmp/verify/'+hashlib.md5((url or '').encode()).hexdigest()[:10]+'.html'
        code=''
        for attempt in range(2):
            r=subprocess.run(['curl','-s','-o',f,'-w','%{http_code}','--max-time','40',url or ''],capture_output=True,text=True)
            code=r.stdout.strip()
            if code=='200': break
            time.sleep(3)
        rec=dict(c); rec['http']=code
        if code!='200':
            rec['result']='read_failed'
        else:
            com=parse_page(f)
            rec['page_commentator']=com
            if not com: rec['result']='no_commentator_announced'
            elif norm(com)==norm(c.get('centre_commentator') or c.get('claimed_commentator')): rec['result']='same'
            else: rec['result']='different'
        rec['checked_at_utc']=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        out.append(rec); time.sleep(1.5)
    json.dump(out,open('/tmp/verify_out.json','w'),ensure_ascii=False,indent=1)
    import collections
    print(collections.Counter(r['result'] for r in out))
    for r in out:
        if r['result']!='same': print(r['result'],r.get('match_key'),r.get('centre_commentator'),'->',r.get('page_commentator'))

if __name__=='__main__':
    main(sys.argv[1])
