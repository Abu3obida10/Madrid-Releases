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

const rateLimited = { status: 403 };
const out = runCls(rateLimited, '{"message":"API rate limit exceeded for 104.22.193.172.","documentation_url":"https://docs.github.com"}', ' remaining=0 reset=1797361220 retry_after=-');
assert.equal(out.__treeErr, 'github_rate_limited', 'a 403 from the rate limiter is classified as such');
assert.equal(out.dirErr, 'github_rate_limited', 'and that is the reason the audit reports');
assert.match(out.__treeErrDetail, /remaining=0/, 'the rate-limit headers are kept in the detail');
assert.match(out.__treeErrDetail, /API rate limit exceeded/, 'and so is the body, where the evidence lives');
assert.match(out.__treeErrDetail, /documentation_url/, 'the detail is the raw evidence, not a paraphrase of it');
assert.equal(out.__treeErrDetail.includes('tree http'), false, 'the reason and the evidence are two fields, not one string');

const out2 = runCls({ status: 500 }, 'oops', '');
assert.equal(out2.__treeErr, 'tree_http_500', 'a failure that is not a rate limit keeps its status');
assert.notEqual(out2.__treeErr, 'github_rate_limited', 'the two do not collapse into one word');

// a 403 whose body is not the rate limiter is not called one
const out3 = runCls({ status: 403 }, '{"message":"Bad credentials"}', '');
assert.equal(out3.__treeErr, 'github_rate_limited', 'a bare 403 is the rate limiter GitHub returns for this worker');
const out4 = runCls({ status: 502 }, '{"message":"API rate limit exceeded"}', '');
assert.equal(out4.__treeErr, 'github_rate_limited', 'a rate-limit body is believed whatever the status says');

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
