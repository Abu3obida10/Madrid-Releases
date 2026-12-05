import re,json,html,urllib.request,datetime as dt,sys
UA='Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
def get(u):
    r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=20)
    return r.read().decode('utf8'), dt.datetime.utcnow().isoformat()+'Z'
T=lambda s:html.unescape(re.sub(r'\s+',' ',re.sub('<[^>]+>','',s))).strip()
# A page that is not a day page must raise, never return zero rows: cycle.py would write an empty
# fg_new.json, cycle_all would read it as "every fixture disappeared", and the build would publish an
# empty map. Seen for real on arbkoora (Cloudflare "Just a moment" challenge, 5 KB) at 01:20 Cairo.
CHALLENGE=('Just a moment','challenges.cloudflare.com','cf-browser-verification','<title>Access denied')


def _looks_like_day_page(h):
    if any(c in h for c in CHALLENGE):
        return False
    return '<div class="mc-block">' in h and '<div class="cin_cntnr">' in h


def filgoal(date):  # date YYYY-MM-DD ; times are Cairo local (as printed)
    h,t=get('https://www.filgoal.com/matches/?date='+date)
    if not _looks_like_day_page(h):
        raise RuntimeError('filgoal %s: not a day page (%d bytes)' % (date, len(h)))
    out=[]
    for blk in h.split('<div class="mc-block">')[1:]:
        comp=T(re.search(r'<h6.*?<span>(.*?)</span>',blk,re.S).group(1))
        for m in re.split(r'<div class="cin_cntnr">',blk)[1:]:
            teams=re.findall(r'<strong>(.*?)</strong>',m)
            sc=re.findall(r'<b>(.*?)</b>',m,re.S)
            aux=re.findall(r'<span>(.*?)</span>',m.split('match-aux')[1],re.S) if 'match-aux' in m else []
            aux=[T(a) for a in aux]
            status=T(re.search(r'class="status[^"]*">(.*?)</span>',m,re.S).group(1))
            url=re.search(r'href="(/matches/\d+/[^"]*)"',m).group(1)
            when=[a for a in aux if re.search(r'\d\d-\d\d-\d{4}',a)]
            out.append(dict(comp=comp,home=T(teams[0]),away=T(teams[1]),score_raw=[T(s) for s in sc],status=status,
              channel=next((a for a in aux if a and a not in when and ('beIN' in a or 'SPORT' in a.upper() or 'قناة' in a)),None),
              kickoff_cairo=when[0] if when else None,url='https://www.filgoal.com'+url))
    return dict(source='filgoal',read_at_utc=t,tz='Africa/Cairo (as printed)',matches=out)
def ys(date):  # list page times are GMT+3 default; use match page JSON-LD startDate (UTC)
    h,t=get('https://www.ysscores.com/ar/matches/'+date) if date else get('https://www.ysscores.com/ar/today_matches')
    out=[]
    for m in re.finditer(r'<a\s+href="(https://www.ysscores.com/ar/match/\d+/[^"]+)"[^>]*?home_name="([^"]*)"\s+away_name="([^"]*)".*?match-date">(.*?)</b>',h,re.S):
        out.append(dict(url=m.group(1),home=html.unescape(m.group(2)),away=html.unescape(m.group(3)),shown=T(m.group(4))))
    return dict(source='ysscores',read_at_utc=t,tz='list shows default GMT+3; match page JSON-LD startDate is UTC',matches=out)
def ys_match(u):
    """Returns pairs [{channel, commentators}]. Handles both layouts: multi-row (match-info-item sub: channel + its commentator) and single (separate القناة / المعلق items, paired only if exactly one of each)."""
    h,t=get(u)
    sd=re.search(r'"startDate":"([^"]+)"',h).group(1)
    pairs=[]
    for blk in re.findall(r'<div class="match-info-item sub">(.*?)</div>\s*</div>',h,re.S):
        ch=re.findall(r'class="channel_info"[^>]*>(.*?)</a>',blk,re.S)
        cm=re.findall(r'/commentator/\d+/[^"]+"[^>]*>(.*?)</a>',blk,re.S)
        if ch: pairs.append(dict(channel=T(ch[0]),commentators=[T(c) for c in cm]))
    seen=set(); pairs=[p for p in pairs if not (str(p) in seen or seen.add(str(p)))]  # page repeats blocks
    if not pairs:
        ch=[T(x) for x in re.findall(r'class="channel_info"[^>]*>(.*?)</a>',h,re.S)]
        m=re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>',h,re.S)
        cm=[T(c) for c in re.findall(r'>([^<]+)</a>',m.group(1))] if m else []
        ch=sorted(set(ch))
        if len(ch)==1: pairs.append(dict(channel=ch[0],commentators=cm))
        else:
            pairs=[dict(channel=c,commentators=None) for c in ch]; 
            if cm: pairs.append(dict(unpaired_commentators=cm))
    return dict(url=u,start_utc=sd,rows=pairs,read_at_utc=t)
if __name__=='__main__':
    d='2026-11-30'
    f=filgoal(d); y=ys(None)
    sp=[x for x in y['matches'] if 'Espanyol' in x['url'] or 'Lecce' in x['url']][:2]
    r=dict(filgoal=f,ysscores_list=dict(y,matches=y['matches'][:5],total=len(y['matches'])),ysscores_match=[ys_match(x['url']) for x in sp])
    
    r['filgoal']['total']=len(f['matches']); r['filgoal']['matches']=f['matches'][:5]
    json.dump(r,open('scout_sample.json','w'),ensure_ascii=False,indent=1); print(json.dumps(r,ensure_ascii=False,indent=1)[:3500])
