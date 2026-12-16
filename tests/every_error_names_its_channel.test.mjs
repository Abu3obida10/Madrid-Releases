import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const payload = fs.readFileSync(path.join(here, '..', 'worker', 'madrid-live.deployed'), 'utf8');

function workerSource(src) {
  for (const p of src.split(/^--[0-9a-f]{16,}(?:--)?$/m)) {
    if (/name="worker\.js"/.test(p)) { const i = p.indexOf('\n\n'); return i < 0 ? p : p.slice(i + 2); }
  }
  return src;
}
const code = workerSource(payload);

/* every line the worker writes into st.err must say which channel wrote it: a line with no channel cannot be
   counted per channel, cannot be filtered, and in the last-15 window it competes with every other channel */
const offenders = [];
let total = 0;
const re = /err\.push\(/g;
let m;
while ((m = re.exec(code)) !== null) {
  total++;
  let depth = 1, j = m.index + m[0].length;
  while (j < code.length && depth > 0) {
    const c = code[j];
    if (c === '(') depth++;
    else if (c === ')') depth--;
    j++;
  }
  const body = code.slice(m.index + m[0].length, j - 1);
  if (!/\bch\s*:/.test(body)) offenders.push({ at: code.slice(0, m.index).split('\n').length, body: body.slice(0, 90) });
}

assert.ok(total > 40, `the payload writes errors in many places (found ${total})`);
assert.deepEqual(offenders, [], `${offenders.length} error line(s) are written without a channel`);
console.log(`every error names its channel (${total} call sites)`);
