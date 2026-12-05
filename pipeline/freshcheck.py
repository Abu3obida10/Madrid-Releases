"""CDN-lag guard. For each published file we read: compare the stamp inside the copy with the newest
commit time for that path (GitHub commits feed). If the copy is older than the newest commit, re-read
with a cache-busting query and then via the contents API raw media type. Writes out/published_freshness.json."""
import json, subprocess, time, datetime as dt
UA='Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
R='https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/'
A='https://api.github.com/repos/Abu3obida10/Madrid-Releases/'
FILES=[('match_live.json','ml_live.json','updated_at'),('match_channels.json','mc_live3.json','updated')]
def sh(*a): return subprocess.run(a,capture_output=True,text=True,timeout=45).stdout
def commit_time(path):
    try: d=json.loads(sh('curl','-s','-A',UA,A+f'commits?path={path}&per_page=1')); return d[0]['commit']['committer']['date'],d[0]['sha'][:7]
    except Exception: return None,None
def stamp(fn,key):
    try: return json.load(open(fn)).get(key)
    except Exception: return None
rep=[]
for path,fn,key in FILES:
    ct,sha=commit_time(path); st=stamp(fn,key); action='fresh'
    if ct and st and st<ct[:19]+'Z' and (dt.datetime.strptime(ct[:19],'%Y-%m-%dT%H:%M:%S')-dt.datetime.strptime(st[:19],'%Y-%m-%dT%H:%M:%S')).total_seconds()>300:
        # copy older than newest commit by >5 min (stamp is written inside the job, commit lands after)
        for how in ('bust','api'):
            if how=='bust': body=sh('curl','-sL','-A',UA,R+path+'?cb='+str(int(time.time())))
            else: body=sh('curl','-sL','-A',UA,'-H','Accept: application/vnd.github.raw',A+'contents/'+path)
            try:
                if json.loads(body).get(key,'')>st: open(fn,'w').write(body); action='refetched via '+how; st=stamp(fn,key); break
            except Exception: pass
        else: action='STALE copy, newer commit exists, refetch failed'
    rep.append(dict(path=path,file_stamp=st,newest_commit_utc=ct,sha=sha,action=action))
    print('FRESH',path,'stamp',st,'newest commit',ct,sha,'->',action)
json.dump(dict(checked_at=dt.datetime.utcnow().isoformat()+'Z',files=rep),open('out/published_freshness.json','w'),indent=1)
