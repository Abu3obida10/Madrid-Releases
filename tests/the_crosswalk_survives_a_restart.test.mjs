// Owner 2026-12-14 (parent 22:51 Cairo): the ys->365 crosswalk was memoised 30 minutes in module memory, so every
// restart paid for the same fetch again. It is stored in the object's own state now and seeded on the first request.
// What the worker LEARNED about a fixture is st.dyn and was always durable - this is only the fetched file.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

test('the audit stores the crosswalk it fetched', () => {
  const i = src.indexOf('pinGames(now)');
  assert.ok(i > 0);
  const j = src.indexOf('xwalk(now)', i);
  const line = src.slice(j, src.indexOf('\n', j));
  assert.ok(/st\.xw=\{at:now,m:xw\}/.test(line), 'the fetched crosswalk must be stored: ' + line);
});

test('the first request after a restart seeds the memo from the stored copy', () => {
  const i = src.indexOf('applyDyn(){ const st=this.st;');
  assert.ok(i > 0, 'applyDyn is gone');
  const head = src.slice(i, src.indexOf('\n', i));
  assert.ok(/st\.xw&&st\.xw\.m/.test(head), 'applyDyn must seed XW from st.xw');
  assert.ok(/XWAt=st\.xw\.at\|\|0/.test(head), 'the stored read time must come back with it');
});
