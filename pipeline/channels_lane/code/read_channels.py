import json,re,html,os,hashlib,subprocess,time,sys,datetime
# Owner 2026-12-18 (parent 14:58 Cairo): the lane runs on a runner, where /downloads does not exist - the state
# directory is the caller's, so the read this lane pays for is the read the feed is built from.
STATE=os.environ.get('CHANNEL_READS_STATE') or '/downloads/pipeline/feed/channel_reads.json'
MC='/tmp/feed/match_center.json'
def now(): return datetime.datetime.now(datetime.timezone.utc)
def pk(s): return datetime.datetime.fromisoformat(s.replace('Z','+00:00'))
def parse(path):
    h=open(path,encoding='utf-8',errors='replace').read()
    chans=[html.unescape(re.sub(r'<[^>]+>','',x.group(2))).strip() for x in re.finditer(r'class="channel_info"[^>]*channel_id="(\d+)"[^>]*>(.*?)</a>',h,flags=re.S)]
    com=None
    m=re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>',h,flags=re.S)
    if m: com=html.unescape(re.sub(r'<[^>]+>','',m.group(1))).strip() or None
    return [c for c in chans if c],com
def urls_for(m):
    for s in (m.get('kickoff_sources') or []):
        if s.get('match_id'): return "https://www.ysscores.com/ar/match/%s" % s['match_id']
    u=m.get('candidate_url')
    if u:
        mid=re.search(r'/match/(\d+)',u)
        if mid: return "https://www.ysscores.com/ar/match/%s" % mid.group(1)
        return u
    return None
def main(limit=40):
    mc=json.load(open(MC))
    state=json.load(open(STATE)) if os.path.exists(STATE) else {}
    t=now()
    up=[m for m in mc['matches'] if m.get('kickoff_utc') and pk(m['kickoff_utc'])>=t]
    up.sort(key=lambda m:m['kickoff_utc'])
    todo=[]
    for m in up:
        u=urls_for(m)
        # 2026-12-13 (parent 04:40Z): a row whose centre entry carries no `kickoff_sources` was never due, because the
        # URL was looked for only on the centre row. Twenty-two Egyptian fixtures sat like that - read once, page
        # known in the state file, and invisible to the rotation ever after. The page the state already names is the
        # page this row is read from.
        if not u:
            u=(state.get(m['match_key']) or {}).get('url')
        if not u: continue
        st=state.get(m['match_key']) or {}
        last=st.get('read_at_utc'); age=None
        if last: age=(t-pk(last)).total_seconds()/3600
        hours_to=(pk(m['kickoff_utc'])-t).total_seconds()/3600
        # 2026-12-12 (parent: focus the gap): the sources announce close to kickoff, so a page inside the window is
        # re-read on a shorter clock - 4 h inside 48 h, 1.5 h inside 12 h, 1 h inside 3 h - instead of a single
        # 12 h rule that left whole cycles with nothing to read while eleven fixtures sat without a channel.
        # 2026-12-13 (parent): the rule stopped at 48 h, so the 370 fixtures beyond it were never due - and their
        # read stamp sat at yesterday's date while the lane called itself fresh (`due now 8` of 377 pages, with 370
        # rows unread for 12 h+). A row the lane never re-reads is not a row it knows: it is `source_stale` with a
        # stamp that says so. Outside 48 h the source has nothing new to say, so 24 h is the clock.
        if (age is None or (hours_to<=3 and age>=1) or (hours_to<=12 and age>=1.5)
                or (hours_to<=48 and age>=4) or (hours_to>48 and age>=24)):
            todo.append((m,u))
    print('upcoming',len(up),'with page',sum(1 for m in up if urls_for(m)),'due now',len(todo))
    os.makedirs('/tmp/ysread',exist_ok=True)
    done=0; got=0; fails=0
    for m,u in todo[:limit]:
        f='/tmp/ysread/'+hashlib.md5(u.encode()).hexdigest()[:10]+'.html'
        code=''
        for attempt in range(2):
            r=subprocess.run(['curl','-sL','-o',f,'-w','%{http_code}','--max-time','40','-A','Mozilla/5.0 (X11; Linux x86_64) Chrome/124',u],capture_output=True,text=True)
            code=r.stdout.strip()
            if code=='200': break
            time.sleep(4)
        if code!='200':
            state[m['match_key']]={'url':u,'read_at_utc':now().strftime('%Y-%m-%dT%H:%M:%SZ'),'http':code,'result':'read_failed'}
            fails+=1
        else:
            chans,com=parse(f)
            state[m['match_key']]={'url':u,'read_at_utc':now().strftime('%Y-%m-%dT%H:%M:%SZ'),'http':code,
                                   'channels':chans,'commentator':com,
                                   'result':'channel_on_page' if chans else 'no_channel_on_page'}
            if chans: got+=1
        done+=1
        if done % 5 == 0:
            json.dump(state,open(STATE,'w'),ensure_ascii=False,indent=1)
        time.sleep(1.8)
    json.dump(state,open(STATE,'w'),ensure_ascii=False,indent=1)
    print('read',done,'with channel',got,'failed',fails,'state size',len(state))
    import collections
    print(collections.Counter(v.get('result') for v in state.values()))
if __name__=='__main__':
    main(int(sys.argv[1]) if len(sys.argv)>1 else 40)
