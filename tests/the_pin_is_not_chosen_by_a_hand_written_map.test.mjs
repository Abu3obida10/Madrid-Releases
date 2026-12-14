// Owner 2026-12-14 (parent 22:48 Cairo): the hand-written MAP365 must not feed the pin audit. 101 entries typed by
// hand, none of them ever checked, and a wrong one is how Trabzonspor v Yablonec published another match's 0-1.
// A fixture whose only id comes from that map is audited like any other: it earns a verdict on team evidence or it
// is refused. This test reads the shipped payload and fails if the audit goes back to the hand map.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

test('the pin audit builds its candidate ids from what the worker learned, not from MAP365', () => {
  const i = src.indexOf('const idsFor=new Map();');
  assert.ok(i > 0, 'the audit no longer builds idsFor at all');
  const line = src.slice(i, src.indexOf('\n', i));
  assert.ok(/st\.dyn/.test(line), 'idsFor must come from st.dyn: ' + line);
  assert.ok(!/MAP365/.test(line), 'idsFor must not come from MAP365: ' + line);
});

test('a pin that is neither learned nor current is dropped, whatever the hand map says', () => {
  const i = src.indexOf('for(const __k of Object.keys(st.pinEv||{})){');
  assert.ok(i > 0, 'the orphan cleanup is gone');
  const block = src.slice(i, i + 600);
  assert.ok(/if\(st\.dyn&&st\.dyn\[__k\]\) continue;/.test(block), block.slice(0, 200));
  assert.ok(!/__mapped\.has/.test(block), 'the hand map must not keep an unlearned pin alive');
});
