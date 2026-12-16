// tests/goal_names_carry_no_marker.test.mjs - a marker inside a name is a field, and the name that is published is
// clean. Owner 2026-12-15 (parent 18:49 Cairo).
//
// The merge that actually runs is the `goals_merge.js` part inside the deployed multipart payload, not the copy at the
// repository root: measured 2026-12-15, the part is 24714 bytes and carries `tokenEq`, the root file is 18538 and does
// not. So the module under test is read out of the payload, the same bytes that are served.
//
// The names below are the ones the served live_ticks.json carried at generation 2026-12-15T19:19:48.572Z, match
// 2026-12-14|20:00|ys:8667|ys:8586, where 365 printed the scorer as `أولي ماكبيرني. [P]` beside goal_type 'normal'.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const PAYLOAD = new URL('../worker/madrid-live.deployed', import.meta.url);
// The boundary is a property of the upload, not a contract: read it off the payload's own first line. Pinned to
// one literal, this test read the whole file as one part when the payload was re-framed, wrote the metadata JSON
// out as the module, and went red with a SyntaxError instead of testing the merge. Owner 2026-12-16 20:00.
const BOUNDARY = readFileSync(PAYLOAD, 'utf8').match(/^--\S+$/m)[0];

function goalsMergePart() {
  const raw = readFileSync(PAYLOAD, 'utf8');
  const part = raw.split(BOUNDARY).find((p) => p.includes('name="goals_merge.js"'));
  assert.ok(part, 'the payload no longer carries a goals_merge.js part');
  const body = part.split('\n\n').slice(1).join('\n\n');
  const dir = mkdtempSync(join(tmpdir(), 'gm-'));
  const file = join(dir, 'goals_merge.mjs');
  writeFileSync(file, body);
  return import(file);
}

const mod = await goalsMergePart();
const { mergeGoals, splitNameMarkers } = mod;

const MARKED = 'أولي ماكبيرني. [P]';
const CLEAN = 'أولي ماكبيرني';

test('a [P] beside the name becomes the penalty field and leaves the name clean', () => {
  const r = splitNameMarkers(MARKED);
  assert.equal(r.name, CLEAN);
  assert.deepEqual(r.markers, ['penalty']);
  assert.deepEqual(r.unparsed_markers, []);
});

test('a marker nobody understands is taken out of the name and recorded, not dropped', () => {
  const r = splitNameMarkers('محمد صلاح [ZZ]');
  assert.equal(r.name, 'محمد صلاح');
  assert.deepEqual(r.markers, []);
  assert.deepEqual(r.unparsed_markers, ['ZZ']);
});

test('(OG) is an own goal, and it does not stay in the name', () => {
  const r = splitNameMarkers('أحمد فتحي (OG)');
  assert.equal(r.name, 'أحمد فتحي');
  assert.deepEqual(r.markers, ['own_goal']);
});

test('a marked spine name reaches the published goal as a penalty with a clean name', () => {
  const out = mergeGoals({
    spine: [{ seq: 1, minute: 21, team: 'home', player: MARKED, first_seen_utc: '2026-12-14T19:00:00Z' }],
    sources: {},
    scoreCap: { home: 1, away: 0 },
  });
  assert.equal(out.goals.length, 1);
  const g = out.goals[0];
  assert.equal(g.name, CLEAN);
  assert.equal(g.goal_type, 'penalty');
  assert.equal(g.penalty, true);
  assert.deepEqual(g.unparsed_markers, []);
});

test('a marked name from a source row is read the same way as a marked spine name', () => {
  const out = mergeGoals({
    spine: [],
    sources: { ys: [{ side: 'away', minute: 54, type: 'normal', player: 'محمود كهربا [P]', event_id: '1' }] },
    scoreCap: { home: 0, away: 1 },
  });
  const g = out.goals[0];
  assert.equal(g.name, 'محمود كهربا');
  assert.equal(g.penalty, true);
  assert.equal(g.goal_type, 'penalty');
});

test('no published name carries a bracket or a marker, whatever the sources printed', () => {
  const out = mergeGoals({
    spine: [{ seq: 1, minute: 5, team: 'home', player: 'أ. حسن [P]', first_seen_utc: '2026-12-14T19:00:00Z' }],
    sources: {
      ys: [
        { side: 'home', minute: 5, type: 'normal', player: 'أحمد حسن (P)', event_id: '2' },
        { side: 'away', minute: 40, type: 'own', player: 'لاعب خصم [OG]', event_id: '3' },
        { side: 'away', minute: 70, type: 'normal', player: 'اسم غامض [Q]', event_id: '4' },
      ],
    },
    scoreCap: { home: 1, away: 2 },
  });
  assert.ok(out.goals.length >= 3, 'the merge must still publish every goal it was given');
  for (const g of out.goals) {
    const name = String(g.name == null ? '' : g.name);
    assert.ok(!name.includes('['), `name carries "[": ${name}`);
    assert.ok(!name.includes(']'), `name carries "]": ${name}`);
    assert.ok(!name.includes('(P)'), `name carries "(P)": ${name}`);
    assert.ok(!name.includes('(OG)'), `name carries "(OG)": ${name}`);
    for (const n of Object.values(g.names_by_source || {})) {
      const s = String(n == null ? '' : n);
      assert.ok(!s.includes('[') && !s.includes(']'), `names_by_source carries a bracket: ${s}`);
    }
    assert.ok(Array.isArray(g.unparsed_markers), 'every goal says what it could not read, even when it is nothing');
  }
});
