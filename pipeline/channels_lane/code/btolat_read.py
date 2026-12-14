"""When the btolat read is due. Parent 2026-12-12: btolat stays as a second witness, but it costs a browser
visit, so it is read on its own clock - once an hour - not on every 30-minute cycle.

  python3 btolat_read.py --check    -> {"due": true|false, "last_read_at": ..., "next_due_in_h": ...}
  python3 btolat_read.py --done     -> record a read now (called after the browser read succeeds)
"""
import json, os, sys, datetime

STATE = '/downloads/pipeline/feed/btolat_reads.json'
EVERY_H = 1.0


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def load():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except Exception:
        return {}


def main():
    st = load()
    last = st.get('last_read_at')
    t = now()
    age = None
    if last:
        age = (t - datetime.datetime.fromisoformat(last.replace('Z', '+00:00'))).total_seconds() / 3600
    if '--done' in sys.argv:
        st['last_read_at'] = t.strftime('%Y-%m-%dT%H:%M:%SZ')
        st['reads'] = int(st.get('reads') or 0) + 1
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(json.dumps({'recorded': st['last_read_at'], 'reads': st['reads']}, ensure_ascii=False))
        return
    due = age is None or age >= EVERY_H
    print(json.dumps({'due': due, 'last_read_at': last,
                      'next_due_in_h': None if due else round(EVERY_H - age, 2)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
