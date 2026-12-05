import json, subprocess, sys, datetime as dt, shutil, os
import window
_WIN = window.win()

# A SOURCE step that fails must not stop the build: the map is rebuilt from the last good copies and the
# failure is printed. A BUILD step (my own script) failing is a real error and stops the run.
source_errors = []


def step(name, args, required=True, keep=None):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        source_errors.append(dict(step=name, returncode=r.returncode, stderr=(r.stderr or '')[-400:]))
        print('SOURCE FAILED', name, 'rc', r.returncode, (r.stderr or '')[-200:])
        if keep and os.path.exists(keep):
            shutil.copyfile(keep, keep.replace('.prev', ''))
            print('  kept previous', keep.replace('.prev', ''))
        return False
    return True


def fetch(name, url, dest, key):
    if os.path.exists(dest):
        shutil.copyfile(dest, dest + '.prev')
    step(name, ['curl', '-sL', '-A', UA, '-o', dest, url], keep=dest + '.prev')
    try:
        d = json.load(open(dest))
        if key not in d:
            raise ValueError('no ' + key)
        return True
    except Exception as e:
        source_errors.append(dict(step=name, error=repr(e)))
        print('SOURCE BAD PAYLOAD', name, repr(e))
        if os.path.exists(dest + '.prev'):
            shutil.copyfile(dest + '.prev', dest)
            print('  kept previous', dest)
        return False

# 1. FilGoal full table. cycle.py writes nothing when the source fails (it exits 1), so the last good
# fg_all2.json stays in place and the build runs on it. A blocked source must not become an empty map.
if os.path.exists('fg_new.json'):
    os.remove('fg_new.json')
_r = subprocess.run([sys.executable, 'cycle.py'], capture_output=True, text=True)
print((_r.stdout or '').strip()[:3000])
if _r.returncode != 0 or not os.path.exists('fg_new.json'):
    source_errors.append(dict(step='filgoal day pages', returncode=_r.returncode, stderr=(_r.stderr or '')[-400:]))
    print('SOURCE FAILED filgoal day pages rc', _r.returncode, '| keeping fg_all2.json as the last good copy')
old = json.load(open('fg_all2.json'))
new = json.load(open('fg_new.json')) if os.path.exists('fg_new.json') else old


def key(m):
    return (m['comp'], m['home'], m['away'], m['date'])


def sig(m):
    return (m.get('utc'), m.get('status'), tuple(m.get('score_raw') or []), m.get('channel'))


O = {key(m): m for m in old}
N = {key(m): m for m in new}
added = [N[k] for k in N if k not in O]
removed = [O[k] for k in O if k not in N]
changed = [(O[k], N[k]) for k in N if k in O and sig(O[k]) != sig(N[k])]
print('FILGOAL old', len(old), 'new', len(new), 'added', len(added), 'removed', len(removed), 'changed', len(changed))
for m in added:
    print('  ADD', m['date'], m['comp'], m['home'], '-', m['away'], m['kickoff_cairo'], m['status'], m.get('channel'))
for m in removed:
    print('  DEL', m['date'], m['comp'], m['home'], '-', m['away'], m['kickoff_cairo'], m['status'])
for o, n in changed:
    print('  CHG', n['date'], n['comp'], n['home'], '-', n['away'], sig(o), '->', sig(n))

if added or removed or changed:
    json.dump(new, open('fg_all2.json', 'w'), ensure_ascii=False, indent=1)
    json.dump(dict(generated_at=dt.datetime.utcnow().isoformat() + 'Z', rows=len(new), window=list(_WIN)),
              open('fg_all2_meta.json', 'w'), ensure_ascii=False, indent=1)

# 2. arbkoora second source, 4 days (a 403 or a timeout leaves ak_days.json as it was)
if os.path.exists('ak_days.json'):
    shutil.copyfile('ak_days.json', 'ak_days.json.prev')
step('arbkoora day pages', [sys.executable, 'arb.py'] + window.dates(),
     keep='ak_days.json.prev')

# 3. live published channel file
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
fetch('match_channels.json', 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_channels.json',
      'mc_live3.json', 'matches')
fetch('match_live.json', 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_live.json',
      'ml_live.json', 'rows')
step('freshcheck', [sys.executable, 'freshcheck.py'])
mc = json.load(open('mc_live3.json'))
print('MATCH_CHANNELS stamp', mc.get('updated'), 'rows', len(mc['matches']))

# 4. compare + rebuild
subprocess.run([sys.executable, 'compare_arb.py'], check=True)
subprocess.run([sys.executable, 'build_merge.py'], check=True)
subprocess.run([sys.executable, 'dedupe.py'], check=True)
subprocess.run([sys.executable, 'unk.py'], check=True)
subprocess.run([sys.executable, 'reconcile_live.py'], check=True)
subprocess.run([sys.executable, 'kickmap.py'], check=True)
# archive every build by its own timestamp: a build that is overwritten cannot answer "what did the map
# say at 13:33" later, and a published copy in the repo is not the same thing as my own build
import shutil as _sh
_km = json.load(open('out/kickoff_map.json'))
_stamp = _km['generated_at'][:19].replace(':', '')
_sh.copyfile('out/kickoff_map.json', 'out/archive/kickoff_map_' + _stamp + 'Z.json')
import hashlib as _hl
_h = _hl.sha256(open('out/kickoff_map.json', 'rb').read()).hexdigest()
open('out/kickoff_map.sha256', 'w').write(_h + '  kickoff_map.json  generated_at ' + _km['generated_at'] + '  rows ' + str(_km['rows']) + '\n')
print('ARCHIVED out/archive/kickoff_map_' + _stamp + 'Z.json  sha256 ' + _h)
subprocess.run([sys.executable, 'xcheck.py'], check=True)
if source_errors:
    print('SOURCE ERRORS this pass:', json.dumps(source_errors, ensure_ascii=False))
