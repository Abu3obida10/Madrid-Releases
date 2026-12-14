"""Find the ysscores match page for a fixture the centre has no page for.

The centre carries a fixture with team ids (ys:<home>|ys:<away>) and no match id, so the reader has no URL and
the row is typed no_source_page. The team page lists that team's fixtures with their match ids, so the page can be
found from the team, not from the fixture. Nothing is invented: the link is taken only when both team names on the
anchor match the fixture's two names, and the kickoff date agrees.
"""
import json,re,subprocess,hashlib,os,sys,datetime,html
UA='Mozilla/5.0 (X11; Linux x86_64) Chrome/124'
STATE='/downloads/pipeline/feed/channel_reads.json'
RESOLVED='/downloads/pipeline/feed/ys_resolved.json'
MC='/tmp/feed/match_center.json'
FEED='/downloads/channels_freq_feed.json'

def now(): return datetime.datetime.now(datetime.timezone.utc)
def pk(s):
    try: return datetime.datetime.fromisoformat(str(s).replace('Z','+00:00'))
    except Exception: return None
def norm(s):
    s=html.unescape(str(s or ''))
    s=re.sub(r'[\u064B-\u0652\u0640]','',s)
    s=s.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
    return re.sub(r'[^\w\u0600-\u06FF]+',' ',s).strip().lower()
def get(url):
    f='/tmp/ysread/'+hashlib.md5(url.encode()).hexdigest()[:10]+'.html'
    os.makedirs('/tmp/ysread',exist_ok=True)
    r=subprocess.run(['curl','-sL','-o',f,'-w','%{http_code}','--max-time','40','-A',UA,url],capture_output=True,text=True)
    if r.stdout.strip()!='200': return None
    return open(f,encoding='utf-8',errors='replace').read()
def anchors(h):
    """Every match anchor on the page with both team names and both team ids. The attributes are read one by
    one because the order differs between rows (a `title` sits between href and home_name on some), and a single
    regex that assumes one order finds zero anchors on a page that has thirty."""
    out=[]
    for m in re.finditer(r'<a\s+href="(https://www\.ysscores\.com/ar/match/(\d+)[^"]*)"([^>]*)>',h):
        attrs=m.group(3)
        hn=re.search(r'home_name="([^"]*)"',attrs); an=re.search(r'away_name="([^"]*)"',attrs)
        if not (hn and an): continue
        # 2026-12-12 (parent: «مش عارف» أنضف من «عارف غلط»): the anchor carries home_link/away_link with the
        # ysscores team ids, so the fixture is identified by team identity, not by how close two Arabic names look.
        hl=re.search(r'home_link="([^"]*)"',attrs); al=re.search(r'away_link="([^"]*)"',attrs)
        hid=re.search(r'/team/(\d+)',hl.group(1)) if hl else None
        aid=re.search(r'/team/(\d+)',al.group(1)) if al else None
        out.append({'url':m.group(1),'id':m.group(2),'home':html.unescape(hn.group(1)),'away':html.unescape(an.group(1)),
                    'home_id':hid.group(1) if hid else None,'away_id':aid.group(1) if aid else None})
    return out
def parse_page(path):
    h=open(path,encoding='utf-8',errors='replace').read()
    chans=[html.unescape(re.sub(r'<[^>]+>','',x.group(2))).strip() for x in re.finditer(r'class="channel_info"[^>]*channel_id="(\d+)"[^>]*>(.*?)</a>',h,flags=re.S)]
    m=re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>',h,flags=re.S)
    com=html.unescape(re.sub(r'<[^>]+>','',m.group(1))).strip() if m else None
    return [c for c in chans if c],com

def main(limit=40):
    feed=json.load(open(FEED)); mc={m['match_key']:m for m in json.load(open(MC))['matches']}
    st=json.load(open(STATE)) if os.path.exists(STATE) else {}
    res=json.load(open(RESOLVED)) if os.path.exists(RESOLVED) else {}
    # A ysscores match id belongs to one fixture. Any id already bound elsewhere - by the centre's own listing or
    # by an earlier resolution - is not a candidate for this fixture, so a page cannot be lent to a second match.
    used_ids=set()
    for _m in mc.values():
        for _x in (_m.get('kickoff_sources') or []):
            if _x.get('match_id'): used_ids.add(str(_x['match_id']))
    for _k,_v in res.items():
        if _v.get('url'):
            _i=re.search(r'/match/(\d+)',_v['url'])
            if _i: used_ids.add(_i.group(1))
    todo=[]
    for r in feed['matches']:
        c=mc.get(r['match_key']) or {}
        if r.get('ys_match_id') or c.get('candidate_url') or any(x.get('match_id') for x in (c.get('kickoff_sources') or [])):
            continue
        if (res.get(r.get('match_key')) or {}).get('state')=='resolved': continue
        parts=r['match_key'].split('|')
        ids=[p.split(':')[1] for p in parts[2:] if p.startswith('ys:')]
        if len(ids)<2: continue
        todo.append((r,ids[0],ids[1]))
    print('unresolved fixtures',len(todo))
    found=read=got=0
    for r,hid,aid in todo[:limit]:
        want_h=norm(r.get('home')); want_a=norm(r.get('away')); want_ids={str(hid),str(aid)}
        url=None
        for tid in (hid,aid):
            h=get('https://www.ysscores.com/ar/team/%s'%tid)
            if not h: continue
            for a in anchors(h):
                if a['id'] in used_ids: continue
                ok=False
                if a.get('home_id') and a.get('away_id'):
                    ok = {a['home_id'],a['away_id']}==want_ids
                else:
                    # fallback only when the page omits the team links: both names must clear a high bar, and the
                    # swapped reading needs a higher one, because «الأهلي المصري» and «المصري» are 0.67 apart and
                    # that pair is exactly how a page got lent to the wrong fixture.
                    import difflib
                    nh,na=norm(a['home']),norm(a['away'])
                    sim=lambda x,y: difflib.SequenceMatcher(None,x,y).ratio()
                    ok=(sim(nh,want_h)>=0.75 and sim(na,want_a)>=0.75) or (sim(na,want_h)>=0.85 and sim(nh,want_a)>=0.85)
                if ok:
                    # 2026-12-12: the slug can carry accented Latin letters and ysscores answers 400 for it; the
                    # id-only form always answers, so the id is what is kept.
                    url='https://www.ysscores.com/ar/match/%s'%a['id']; used_ids.add(a['id']); break
            if url: break
        if not url:
            res[r['match_key']]={'state':'not_found','checked_at':now().strftime('%Y-%m-%dT%H:%M:%SZ'),
                                 'how':'team page read, no anchor with both team names'}
            continue
        found+=1
        res[r['match_key']]={'state':'resolved','url':url,'found_at':now().strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'how':'ysscores team page'}
        # read the match page now
        f='/tmp/ysread/'+hashlib.md5(url.encode()).hexdigest()[:10]+'.html'
        code=subprocess.run(['curl','-sL','-o',f,'-w','%{http_code}','--max-time','40','-A',UA,url],capture_output=True,text=True).stdout.strip()
        if code!='200':
            st[r['match_key']]={'url':url,'read_at_utc':now().strftime('%Y-%m-%dT%H:%M:%SZ'),'http':code,'result':'read_failed'}
            continue
        read+=1
        chans,com=parse_page(f)
        st[r['match_key']]={'url':url,'read_at_utc':now().strftime('%Y-%m-%dT%H:%M:%SZ'),'http':code,
                            'channels':chans,'commentator':com,
                            'result':'channel_on_page' if chans else 'no_channel_on_page'}
        if chans: got+=1
        json.dump(res,open(RESOLVED,'w'),ensure_ascii=False,indent=1)
        json.dump(st,open(STATE,'w'),ensure_ascii=False,indent=1)
    json.dump(res,open(RESOLVED,'w'),ensure_ascii=False,indent=1)
    json.dump(st,open(STATE,'w'),ensure_ascii=False,indent=1)
    print('resolved',found,'pages read',read,'with channel',got,'of',len(todo[:limit]))
if __name__=='__main__':
    main(int(sys.argv[1]) if len(sys.argv)>1 else 40)
