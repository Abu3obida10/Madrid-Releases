"""A row that is not live is finished or gone, never UNKNOWN, and "live" is two conditions.

Owner 2026-12-13 (parent 22:57Z), three rules:
  1. a row is live only if its last read is under LIVE_READ_MAX_MIN (30) minutes old AND its kickoff is under
     KICKOFF_AGE_UNKNOWN_MIN (210) minutes ago;
  2. a row that is not live any more is `finished` when we have a score - with score_stale true - and leaves the
     document when we have none; UNKNOWN is never published;
  3. any published UNKNOWN fails and is named.

The read window is 30 minutes, and that is not a comfort number: the read lane's own ceiling is 41.3 min per hourly
pass (the comment at the guard measures it), so a match being played can sit 30+ minutes without a re-read. That is
why the read age marks a row `read_stale` and does not rewrite its status - a match nobody re-read is not a match we
know is over. Only the kickoff bound ends a live claim.

The source under test is the committed payload with everything in worker/pending/ applied - the worker as it would be
once this ships - so the change is visible as something still to deploy and the payload keeps matching the worker.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests import pending_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');

function block(startMarker) {
  const i = src.indexOf(startMarker);
  if (i < 0) return null;
  let d = 0, j = src.indexOf('{', i);
  for (let k = j; k < src.length; k++) {
    if (src[k] === '{') d++;
    else if (src[k] === '}') { d--; if (d === 0) return src.slice(i, k + 1); }
  }
  return null;
}
function constOf(name) {
  const m = new RegExp('const ' + name + '\\s*=\\s*([0-9]+);').exec(src);
  return m ? Number(m[1]) : null;
}
const eff = block('function __effStatus(');
const kick = block('function mlKickAgeMin(');
if (!eff || !kick) { console.log(JSON.stringify({error: 'the status function is not in this file'})); process.exit(2); }

const env = [
  'const KICKOFF_AGE_UNKNOWN_MIN=' + constOf('KICKOFF_AGE_UNKNOWN_MIN') + ';',
  'const LIVE_READ_MAX_MIN=' + constOf('LIVE_READ_MAX_MIN') + ';',
  kick, eff, 'return __effStatus;',
].join('\n');
const effStatus = new Function(env)();

const now = Date.parse('2026-12-13T21:00:00Z');
const min = (n) => now - n * 60e3;
const key = (agoMin) => {
  const t = new Date(min(agoMin));
  const p = (x) => String(x).padStart(2, '0');
  return t.getUTCFullYear() + '-' + p(t.getUTCMonth() + 1) + '-' + p(t.getUTCDate()) + '|' +
         p(t.getUTCHours()) + ':' + p(t.getUTCMinutes()) + '|ys:1|ys:2';
};
const out = {};
out.read_window = constOf('LIVE_READ_MAX_MIN');
out.kickoff_bound = constOf('KICKOFF_AGE_UNKNOWN_MIN');
// in play, read five minutes ago, kicked off an hour ago
out.fresh_live = effStatus({status365: 'LIVE', lastSeenAt: min(5)}, now, key(60));
// the same row read 45 minutes ago: the read lane can legitimately be that far behind, and the status must not move
out.unread_live = effStatus({status365: 'LIVE', lastSeenAt: min(45)}, now, key(60));
// kickoff four hours ago with a fresh read and a score: the match is over
out.over_with_score = effStatus({status365: 'LIVE', lastSeenAt: min(5), h: 2, a: 1}, now, key(240));
// kickoff four hours ago with a fresh read and no score: not known, and the retirement pass decides
out.over_without_score = effStatus({status365: 'LIVE', lastSeenAt: min(5)}, now, key(240));
// a finished row is finished whatever its age
out.finished = effStatus({status365: 'FT', lastSeenAt: min(500)}, now, key(600));

// the retirement pass, run from the shipped source, on both shapes it is given
const retire = block('function __retireUnknown(');
if (!retire) { console.log(JSON.stringify({error: 'the retirement pass is not in this file'})); process.exit(2); }
const retireUnknown = new Function(retire + '; return __retireUnknown;')();
const asObject = {
  a: {status: 'UNKNOWN', home_goals: 1, away_goals: 0, minute: 45, status_text: 'x'},
  b: {status: 'unknown', home_goals: null, away_goals: null, minute: 3},
  c: {status: 'LIVE', home_goals: 0, away_goals: 0},
  d: {status: 'finished', home_goals: 2, away_goals: 2},
};
const rObj = retireUnknown(asObject, now, 'finished');
out.retired = {keys: Object.keys(asObject), a: asObject.a, counts: rObj};
const asArray = [
  {match_key: 'a', status: 'UNKNOWN', home_goals: 3, away_goals: 1},
  {match_key: 'b', status: 'unknown', home_goals: null, away_goals: null},
  {match_key: 'c', status: 'LIVE', home_goals: 0, away_goals: 0},
  // the mirror-appended shape measured on the served match_live.json at 00:14Z: no `status` key at all, the word is
  // in `match_status`, and there is no score
  {match_key: 'd', status: null, match_status: 'unknown', state: 'appended_by_mirror'},
];
const rArr = retireUnknown(asArray, now, 'finished');
// the live_ticks word is FT, the match_live word is finished - the caller decides, because the app reads `status ==
// "FT"` for isFullTime and `OVER = {FT, AET, PEN, FINISHED}`, and reads lowercase `finished` as still live
const objFT = {x: {status: 'UNKNOWN', home_goals: 1, away_goals: 0}};
retireUnknown(objFT, now, 'FT');
out.words = {obj: objFT.x.status, arr: rArr.finished};
out.retiredArray = {keys: asArray.map(r => r.match_key), counts: rArr, first: asArray[0]};
console.log(JSON.stringify(out));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class ARowThatIsNotLiveIsNotUnknown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'h.js')
        with open(h, 'w', encoding='utf8') as fh:
            fh.write(HARNESS)
        src = os.path.join(d, 'worker.deployed')
        with open(src, 'w', encoding='utf8') as fh:
            fh.write(pending_worker.source())
        out = subprocess.run(['node', h, src], capture_output=True, text=True)
        if out.returncode != 0:
            raise AssertionError(out.stdout + out.stderr)
        cls.r = json.loads(out.stdout.strip().splitlines()[-1])

    def test_the_two_conditions_are_the_numbers_the_parent_set(self):
        self.assertEqual(30, self.r['read_window'])
        self.assertEqual(210, self.r['kickoff_bound'])

    def test_a_match_in_play_that_was_read_keeps_its_status(self):
        self.assertEqual('LIVE', self.r['fresh_live'])

    def test_a_match_in_play_nobody_re_read_does_not_become_unknown(self):
        self.assertEqual('LIVE', self.r['unread_live'])

    def test_a_match_past_the_kickoff_bound_with_a_score_is_finished(self):
        self.assertEqual('FT', self.r['over_with_score'])

    def test_a_match_past_the_kickoff_bound_without_a_score_is_not_live(self):
        self.assertIn(self.r['over_without_score'], ('UNKNOWN', None))

    def test_a_finished_row_stays_finished(self):
        self.assertEqual('FT', self.r['finished'])

    def test_an_unknown_row_with_a_score_is_published_as_finished_and_says_the_score_is_stale(self):
        a = self.r['retired']['a']
        self.assertEqual('finished', a['status'])
        self.assertTrue(a['score_stale'])
        self.assertEqual(1, a['home_goals'])

    def test_an_unknown_row_without_a_score_leaves_the_document(self):
        self.assertNotIn('b', self.r['retired']['keys'])
        self.assertEqual(1, self.r['retired']['counts']['dropped'])

    def test_the_word_is_the_documents_own(self):
        # live_ticks rows are FT, match_live rows are lowercase finished; the app reads status == "FT" and OVER with
        # uppercase FINISHED, so one shared word would hide four finished rows from isFullTime
        self.assertEqual('FT', self.r['words']['obj'])
        self.assertEqual(1, self.r['words']['arr'])

    def test_no_unknown_is_left_to_publish(self):
        self.assertEqual(0, self.r['retired']['counts']['unknown_published'])
        self.assertEqual(0, self.r['retiredArray']['counts']['unknown_published'])

    def test_the_match_live_document_gets_the_same_rule(self):
        self.assertEqual(['a', 'c'], self.r['retiredArray']['keys'], 'the mirror row with no status must be dropped too')
        self.assertEqual('finished', self.r['retiredArray']['first']['status'])
        self.assertTrue(self.r['retiredArray']['first']['score_stale'])
        self.assertEqual(0, self.r['retiredArray']['counts']['unknown_published'])

    def test_a_live_row_is_not_touched_by_the_retirement_pass(self):
        self.assertIn('c', self.r['retired']['keys'])


if __name__ == '__main__':
    unittest.main()
