// A counter that is computed and thrown away is not a counter. `__retireUnknown` drops an UNKNOWN row with no
// numeric score from the served file in the same cycle; the counts existed only inside the builder. This asserts
// they are written to state and published on /debug by name.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// the three counts are still computed
assert.match(src, /__g\.dropped_no_score=__ret\.dropped/, 'the live_ticks drop count must still be computed');
assert.match(src, /__g\.unknown_published_live_ticks=__ret\.unknown_published/, 'the published-unknown count must still be computed');
assert.match(src, /this\.st\.retiredMl=\{finished:__retMl\.finished,dropped:__retMl\.dropped/, 'match_live keeps its own record');

// and they now leave the builder
const state = src.match(/this\.st\.ltRet=\{([^}]*)\}/);
assert.ok(state, 'the live_ticks counts must be written to state');
for (const field of ['finished_from_unknown', 'dropped_no_score', 'unknown_published', 'at']) {
  assert.ok(state[1].includes(field), `st.ltRet must carry ${field}`);
}

// and they are on the route, by name, so the number is read and not inferred
for (const field of ['dropped_no_score:', 'unknown_published_live_ticks:', 'finished_from_unknown:', 'retired_ml:']) {
  assert.ok(src.includes(field), `/debug must publish ${field}`);
}
console.log('retire counters: written to state and published on /debug');
