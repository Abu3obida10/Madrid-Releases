"""Name the reason on a row the status vocabulary test refuses, instead of stopping the publish.

Owner 2026-12-08 (parent 04:15Z). On 2026-12-07 the centre published nothing for 24 minutes, 21:06:55Z to
21:33:10Z: seven dispatched runs each died in 12-13s because tests.test_center_status_vocabulary refused ONE
row - postponed|ys:7866|ys:207873, status null with an empty status_unresolved - after the builder had already
written a good 495-row file. One malformed row stopped the whole product, and nobody was told for 24 minutes.

The vocabulary test exists for a real reason: the app treats a status it does not know as not_started, so a
stray word hides a fixture from an upcoming list. That is why the row is not dropped and not guessed at. It is
published with no status and with its reason in status_unresolved, which is the shape the app already reads and
the shape the builder's own resolve_status() produces. Everything else in the file publishes normally.

Run it between the build and the publish gate:
    python3 scripts/build_match_center.py
    python3 scripts/quarantine_centre_rows.py
    python3 scripts/run_tests.py tests.test_center_status_vocabulary

Exit 0 when the vocabulary test passes, or when every row it refused could be quarantined and the test then
passes. Exit non-zero when the failure is not row-shaped (a unit test inside the module, an unreadable file),
so a real defect still stops the run exactly as it does today.
"""
import json
import os
import re
import subprocess
import sys
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
TEST = 'tests.test_center_status_vocabulary'
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as bmc  # noqa: E402
import feed_stamp  # noqa: E402


def run_vocab_test():
    p = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'run_tests.py'), TEST],
                       cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def offending_keys(out):
    """The match_keys the test printed. Every key it names is a row key, so it carries a pipe."""
    keys = set()
    for tok in re.findall(r"['\"]([^'\"\n]*\|[^'\"\n]*)['\"]", out):
        if '|' in tok and len(tok) < 200:
            keys.add(tok)
    return keys


def repair_rows(doc, keys, now):
    """Return (doc, quarantined). No I/O, so the gate's decision can be tested on a document.

    A row the app cannot read gets no status and a reason; a row the app already reads is left exactly as it is,
    even when the test named it for some other reason.
    """
    quarantined = []
    for r in doc.get('matches') or []:
        if r.get('match_key') not in keys:
            continue
        word = r.get('status')
        if word in bmc.APP_STATUSES:
            continue
        r['status_unresolved'] = (
            'quarantined at publish time %s: the row carried status %r, which the app does not know, so it is '
            'published with no status and this reason rather than stopping the whole file' % (now, word))
        r['status'] = None
        quarantined.append(r.get('match_key'))
    return doc, quarantined


def main():
    rc, out = run_vocab_test()
    if rc == 0:
        print('status vocabulary: clean, nothing quarantined')
        return 0
    keys = offending_keys(out)
    if not keys:
        print('status vocabulary: failed and named no row, so this is not a row-shaped failure - stopping')
        print(out[-2000:])
        return rc
    with open(CENTER, encoding='utf-8') as f:
        doc = json.load(f)
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc, quarantined = repair_rows(doc, keys, now)
    if not quarantined:
        print('status vocabulary: failed, named %d row(s), but none of them was a status word this gate can '
              'quarantine - stopping' % len(keys))
        print(out[-2000:])
        return rc
    feed_stamp.save_feed(CENTER, doc)
    rc2, out2 = run_vocab_test()
    if rc2 != 0:
        print('status vocabulary: still failing after quarantining %d row(s) - stopping' % len(quarantined))
        print(out2[-2000:])
        return rc2
    for k in quarantined:
        print('::warning::centre row quarantined: %s (status published as null, reason in status_unresolved)' % k)
    print('status vocabulary: %d row(s) quarantined, the rest of the file publishes' % len(quarantined))
    return 0


if __name__ == '__main__':
    sys.exit(main())
