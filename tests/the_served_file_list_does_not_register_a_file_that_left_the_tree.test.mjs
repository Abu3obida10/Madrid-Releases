// node tests/the_served_file_list_does_not_register_a_file_that_left_the_tree.test.mjs
// 2026-12-15 (parent 13:47 Cairo): /v1/files answers 503 with `"error":"repo_missing"` and `repo_missing:["ys_cards.json"]`
// - a file this worker still registers as served, which the repo stopped publishing at commit 0cd1e541e because it has
// no reader in the app (scripts/publish_integrity.py lists it in REMOVED_FROM_SERVING). A registered name with no bytes
// behind it is exactly the failure that route exists to report, so it is reporting it correctly: the register is wrong.
// The cost is not cosmetic - served_refs_guard.py and check_served_matches_committed.py both stop at the 503 and return
// "NOT A PASS - nothing was compared", so guards-worker has been red every hour with nothing compared.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

function setBody(src, name) {
  const m = src.match(new RegExp(name + '\\s*=\\s*new Set\\(\\['));
  if (!m) return null;
  const start = m.index + m[0].length;
  return src.slice(start, src.indexOf(']', start));
}

for (const name of ['__LV_FILES', '__LV_REPO_FILES']) {
  const body = setBody(payload, name);
  assert.ok(body, name + ' is in the shipped payload');
  assert.ok(!body.includes('"ys_cards.json"'), name + ' does not register ys_cards.json as served');
  assert.ok(body.includes('"ys_lineups_history.json"'), name + ' still registers the files beside it');
  assert.ok(body.includes('"team_name_map.json"'), name + ' still registers the files beside it');
}

// the two files publish_integrity.py also lists as removed from serving must not be registered either
for (const gone of ['combined_match_table.json', 'live_news.json']) {
  const body = setBody(payload, '__LV_FILES') || '';
  assert.ok(!body.includes('"' + gone + '"'), '__LV_FILES does not register ' + gone);
}

console.log('served file list: 8 assertions passed');
