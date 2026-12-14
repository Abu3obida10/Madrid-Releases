// node tests/the_centre_answers_one_shape.test.mjs
// 2026-12-14 (parent 12:31 and 12:33 Cairo): /match_center.json answered two different documents from the same
// address. Measured 12:31Z by the auditor: one read in seven returned 793 rows with 87 keys and a 00:09:49Z stamp;
// the six around it returned the slim 859 rows with 7 keys at 10:21:46Z. The cause is in the worker, not the cache:
// __keyBridges prefers match_center.slim.json and falls back to the full match_center.json, and the derived-centre
// route served whichever document it held. The parent's decision: the full document is PROJECTED to the slim shape,
// not replaced by it - a 503 would draw an empty centre, and an empty screen is worse than an old one - and the shape
// that was served travels on the response so a reader never has to open the document to know what it got.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// The slim shape the app reads, as scripts/build_center_slim.py states it.
const SLIM = ['match_key', 'legacy_keys', 'status', 'kickoff_utc', 'score', 'status_as_of', 'updated_at'];

assert.ok(payload.includes("__KB.centre_source==='match_center.slim.json'"),
  'the route has to know whether it is holding the slim document or the full one');
assert.ok(payload.includes("'x-centre-source'"), 'the shape served is on the response');
assert.ok(payload.includes("'x-centre-rows'"), 'the row count served is on the response');
assert.ok(payload.includes("'x-centre-shape-keys'"), 'the key count served is on the response');

const m = payload.match(/base\.matches=base\.matches\.map\(r=>r\?\{([^}]*)\}:r\);/);
assert.ok(m, 'the full document is projected to the slim shape, not served as it stands');
const projected = m[1].split(',').map(s => s.split(':')[0].trim()).filter(Boolean);
assert.deepEqual(projected, SLIM, 'the projection carries exactly the fields the slim file carries');

assert.ok(!payload.includes("status:503,headers:H})}"), 'a missing slim file is not answered with a 503 and an empty screen');

console.log('centre shape: 6 assertions passed');
