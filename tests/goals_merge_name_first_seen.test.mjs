// Owner 2026-12-14 (parent 21:40 Cairo): a name's time is when the NAME appeared, not when the goal appeared.
// Measured on the Al Ahly x Petrol Asyut match: 365scores carried the 71' goal at 19:34:15.448Z with player null,
// and ysscores named "محمد عيد" at 19:34:35Z. Ranked on the goal's first_seen_utc, name_source says "365" - a
// source that had no name - and whoever measures the merge's latency builds on a false number.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mergeGoals } from '../goals_merge.js';

const spine = {
  seq: 4, minute: 71, team: 'away', player: 'محمد عيد', player_photo: null, assist: null,
  first_seen_utc: '2026-12-14T19:34:15.448Z',      // the goal
  name_first_seen_utc: '2026-12-14T19:34:35.000Z', // the name
};
const sources = { ys: [{ side: 'away', minute: 71, type: 'normal', player: 'محمد عيد', first_seen_utc: '2026-12-14T19:34:35.000Z' }] };

test('the name is credited to the source that printed it, at the time it printed it', () => {
  const r = mergeGoals({ spine: [spine], sources, scoreCap: { home: 3, away: 1 } });
  assert.equal(r.goals.length, 1);
  const g = r.goals[0];
  assert.equal(g.name, 'محمد عيد');
  assert.equal(g.name_first_seen_utc, '2026-12-14T19:34:35.000Z',
    'the name carries the name stamp, not the goal stamp');
  assert.equal(g.source_count, 2, 'two sources named the same player');
});

test('with no name stamp the goal stamp still ranks, as before', () => {
  const bare = { ...spine }; delete bare.name_first_seen_utc;
  const r = mergeGoals({ spine: [bare], sources: {}, scoreCap: { home: 3, away: 1 } });
  assert.equal(r.goals[0].name_first_seen_utc, '2026-12-14T19:34:15.448Z');
});
