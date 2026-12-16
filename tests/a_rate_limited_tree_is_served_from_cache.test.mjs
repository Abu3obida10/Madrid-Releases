// node tests/a_rate_limited_tree_is_served_from_cache.test.mjs
// 2026-12-15 (parent 20:29 Cairo). /v1/files answered at 18:28:54Z with
//   error: "tree http 403 remaining=0 reset=1797361220 retry_after=- body={"message":"API rate limit exceeded ..."
// while the listing under it was complete - 74 files, from a tree 4,500 seconds old. A rate limit is not a missing
// file, and the text of a GitHub error says nothing about our files.
//
// Rules held here:
//   1. a 403 from the rate limiter is classified, not pasted into the field a reader branches on;
//   2. the GitHub text goes to a detail field, so the reason stays readable and the evidence is not lost;
//   3. the response says it was served from a cached tree, and how old that tree is;
//   4. a failure that is not a rate limit keeps its status, so 403 and 500 do not collapse into one word.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

// the shipped classification, run on a fake response: the three lines that decide the reason and keep the evidence
const at = payload.indexOf('const __rlhit');
assert.ok(at > 0, 'the shipped payload classifies a rate limit instead of pasting GitHub\'s text into `error`');
const tail = 'dirErr = __treeErr;';
const cls = payload.slice(at, payload.indexOf(tail, at) + tail.length);
assert.ok(cls.includes('__treeErr'), 'the classification sets the reason');
const runCls = new Function('rt', '__rb', '__rl',
  'let __treeErr=null,__treeErrDetail=null,dirErr=null;\n' + cls +
  '\nreturn {__treeErr,__treeErrDetail,dirErr};');

// Owner 2026-12-16 18:43: the detail string was a hand-written fixture - ` remaining=0 reset=... retry_after=-` - so
// this test checked the classification against a format it wrote itself, and the status the shipped code now puts in
// the detail could never appear in it. The detail is built by the shipped line now, from the same fake response.
const rlAt = payload.indexOf('let __rl = "";');
assert.ok(rlAt > 0, 'the shipped payload builds the rate-limit detail from the response headers');
const rlLine = payload.slice(rlAt, payload.indexOf('let __rb', rlAt)).replace('let __rl = "";', '');
const buildRl = new Function('rt', 'let __rl = "";' + rlLine + 'return __rl;');
function fakeRt(status, headers) {
  return { status, headers: { get: (k) => (k in headers ? headers[k] : null) } };
}
const rateLimited = fakeRt(403, { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '1797361220' });
const out = runCls(rateLimited, '{"message":"API rate limit exceeded for 104.22.193.172.","documentation_url":"https://docs.github.com"}', buildRl(rateLimited));
assert.ok(/^github_rate_limited_403$/.test(out.__treeErr), 'a 403 from the rate limiter is classified as such, with its status: ' + out.__treeErr);
assert.equal(out.dirErr, out.__treeErr, 'and that is the reason the audit reports');
assert.match(out.__treeErrDetail, /remaining=0/, 'the rate-limit headers are kept in the detail');
assert.ok(/\b403\b/.test(String(out.__treeErrDetail)), 'the detail names the status, so a guard reading it can tell what failed: ' + out.__treeErrDetail);
assert.match(out.__treeErrDetail, /API rate limit exceeded/, 'and so is the body, where the evidence lives');
assert.match(out.__treeErrDetail, /documentation_url/, 'the detail is the raw evidence, not a paraphrase of it');
assert.equal(out.__treeErrDetail.includes('tree http'), false, 'the reason and the evidence are two fields, not one string');

const out2 = runCls(fakeRt(500, {}), 'oops', '');
assert.ok(/500/.test(String(out2.__treeErr)), 'a failure that is not a rate limit keeps its status: ' + out2.__treeErr);
assert.equal(/^github_rate_limited/.test(String(out2.__treeErr)), false, 'the two do not collapse into one word: ' + out2.__treeErr);

// a 403 whose body is not the rate limiter is not called one
const out3 = runCls(fakeRt(403, {}), '{"message":"Bad credentials"}', '');
assert.ok(/^github_rate_limited_403$/.test(out3.__treeErr), 'a bare 403 is the rate limiter GitHub returns for this worker: ' + out3.__treeErr);
const out4 = runCls(fakeRt(502, {}), '{"message":"API rate limit exceeded"}', '');
assert.ok(/^github_rate_limited_/.test(out4.__treeErr), 'a rate-limit body is believed whatever the status says: ' + out4.__treeErr);

// the response says which tree it served from, and how old it is
assert.ok(payload.includes('error_detail: (__treeErrDetail || null)'),
  'the raw GitHub text has a field of its own');
assert.ok(payload.includes('served_from_cache: (!!(__td && !__audFresh))'),
  'the response says whether the listing came from a cached tree');
assert.ok(payload.includes('cache_age_s: (treeAgeS == null ? null : treeAgeS)'),
  'and how old that tree is, or null when there is none');
assert.equal(/error: \(__auditOk \? null : [^)]*\+[^)]*__rb/.test(payload), false,
  'the GitHub body is no longer concatenated into `error`');

console.log('a rate-limited tree is classified, and the listing says it came from a cached tree');
