#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Serve every file the app reads with no cache, and stop the headers claiming freshness.

2026-12-16 (parent 05:31 Cairo). /match_stats.json served sha256 0a4af5bb / updated_at 03:17:19Z
for two hours while origin/main carried e895888e / 03:27:12Z, and raw.githubusercontent.com
answered the current file to every reader that asked with a cache buster, without one, and with
Cache-Control: no-cache. The stale copy was made by this worker's own path:

  __lvRepoPassthrough fetched with cf:{cacheTtl:60, cacheEverything:true} in one-minute buckets,
  answered with "cache-control: public, max-age=60", and read the stamp with a regex over the
  first 4096 bytes - so on a 7.3 MB file the regex missed, x-published-at fell back to the read
  time, and the header said "fresh" about a body it had not dated.

The allowlist in __ghRaw0 was the same defect in another place: two files were exempted by name
on 2026-12-14 after a 2-second cache showed up as minutes of delay, and match_stats.json was not
on it. A white list gets forgotten. Inverted here: no cache by default, opt in by name with the
reason beside it.

Every anchor must appear exactly once. Missing or doubled is a hard failure.
"""
import argparse
import hashlib
import sys

EDITS = [
    ("the served file is fetched with no cache at all",
     'const res = await fetch(url, { signal: ctl.signal, headers: { "cache-control": "max-age=60" }, cf: { cacheTtl: 60, cacheEverything: true } });',
     '/* 2026-12-16 (parent 05:31 Cairo): this line held match_stats.json for two hours while raw answered\n'
     '     the current file. A served file is fetched with no cache: the edge is not the place to save a read. */\n'
     '    const res = await fetch(url, { signal: ctl.signal, headers: { "cache-control": "no-cache" }, cache: "no-store" });'),
    ("the stamp is read from the whole file, not the first 4 KB",
     '  const head = text.slice(0, 4096);\n  const m = head.match(/"updated_at"\\s*:\\s*"([^"]+)"/) || head.match(/"updated"\\s*:\\s*"([^"]+)"/) || head.match(/"generated_utc"\\s*:\\s*"([^"]+)"/);',
     '  /* 2026-12-16 (parent 05:31 Cairo): a 7.3 MB file has no updated_at in its first 4096 bytes, so the\n'
     '     regex missed and the header fell back to the read time. Read the whole text; a miss stays a miss. */\n'
     '  const m = text.match(/"updated_at"\\s*:\\s*"([^"]+)"/) || text.match(/"updated"\\s*:\\s*"([^"]+)"/) || text.match(/"generated_utc"\\s*:\\s*"([^"]+)"/);'),
    ("the response is no-store and an unknown stamp says null",
     '"cache-control": "public, max-age=60", "x-file": file, "x-source": "repo-fresh", "x-published-at": stamp || new Date().toISOString(),',
     '"cache-control": "no-store", "x-file": file, "x-source": "repo-fresh", "x-published-at": stamp || null,'),
    ("the fetch cache rule is inverted: no cache unless a file earns one by name",
     'const __NO_CACHE = file === "match_center.json" || file === "live_ticks.json";',
     '/* 2026-12-16 (parent 05:31 Cairo): the allowlist was the defect. Two files were exempted by name on\n'
     '   2026-12-14 after a 2-second cache read as minutes of delay, and match_stats.json - 7.3 MB, two cards on\n'
     '   the screen - was not on it and sat two hours behind. Inverted: every served file is read with no cache,\n'
     '   and a file that wants one has to be named here with the measurement that shows the cache is safe. */\n'
     '  const __CACHE_OK = new Set([]); /* empty on purpose: no served file has earned a cache */\n'
     '  const __NO_CACHE = !__CACHE_OK.has(file);'),
    ("and the cache branch is gone, not merely unreachable",
     '__NO_CACHE ? { headers: { "user-agent": "madrid-live" }, cache: "no-store" } : { headers: { "user-agent": "madrid-live" }, cf: { cacheTtl: 2, cacheEverything: true } }',
     '{ headers: { "user-agent": "madrid-live" }, cache: __NO_CACHE ? "no-store" : "default" }'),
    ("the serve path records what it served",
     '  const cyc = await __lvCycle(env);\n  return new Response(text, { status: 200, headers: { "content-type": "application/json", "cache-control": "no-store", "x-file": file, "x-source": "repo-fresh", "x-published-at": stamp || null,',
     '  const cyc = await __lvCycle(env);\n'
     '  /* 2026-12-16 (parent 05:31 Cairo): "publish the served size and the key count per large file so the\n'
     '     difference between a file in the repo and a file served shows up in a number". A key count needs a\n'
     '     parse, and a 7.3 MB parse on the serve path is a cost the screen pays for; past 2 MB it says why. */\n'
     '  try { (globalThis.__SRV = globalThis.__SRV || {})[file] = { at: new Date().toISOString(), bytes: text.length,\n'
     '    keys: text.length <= 2000000 ? Object.keys(JSON.parse(text)).length : null,\n'
     '    keys_reason: text.length <= 2000000 ? null : "file_too_large_to_count_keys_on_the_serve_path",\n'
     '    cache: false, stamp: stamp || null }; } catch (e) { (globalThis.__SRV = globalThis.__SRV || {})[file] = { at: new Date().toISOString(), bytes: text.length, keys: null, keys_reason: String((e && e.message) || e).slice(0, 60), cache: false, stamp: stamp || null }; }\n'
     '  return new Response(text, { status: 200, headers: { "content-type": "application/json", "cache-control": "no-store", "x-file": file, "x-source": "repo-fresh", "x-published-at": stamp || null,'),
    ("the map is global: the serve path and /debug are not the same module",
     'const __METRICS = { stats_n: 0, stats_bytes: 0,',
     '/* 2026-12-16: globalThis, not a module const - the serve path and the /debug builder do not share\n   a module scope, and a module const read from the other one is a ReferenceError on every /debug call. */\nconst __SRV = (globalThis.__SRV = globalThis.__SRV || {});\nconst __METRICS = { stats_n: 0, stats_bytes: 0,'),
    ("/debug publishes it",
     'max_read_age_s:(()=>{let mx=null;',
     'served_sizes:(globalThis.__SRV||{}),max_read_age_s:(()=>{let mx=null;'),
]

REQUIRED = [
    'const __CACHE_OK = new Set([]);',
    'const __NO_CACHE = !__CACHE_OK.has(file);',
    'cache: "no-store" });',
    'const m = text.match(/"updated_at"',
    '"x-published-at": stamp || null,',
    'const __SRV = (globalThis.__SRV = globalThis.__SRV || {});',
    '(globalThis.__SRV = globalThis.__SRV || {})[file] = { at: new Date().toISOString(), bytes: text.length,',
    'served_sizes:(globalThis.__SRV||{}),',
]
FORBIDDEN = [
    'cacheEverything: true',
    '"cache-control": "public, max-age=60", "x-file": file',
    'file === "match_center.json" || file === "live_ticks.json"',
]


def port(text):
    for name, old, new in EDITS:
        n = text.count(old)
        if n != 1:
            raise SystemExit("anchor %r for %s appears %d times, expected exactly 1" % (old[:70], name, n))
        text = text.replace(old, new)
    for want in REQUIRED:
        if want not in text:
            raise SystemExit("ported payload is missing %r" % want[:70])
    for bad in FORBIDDEN:
        if bad in text:
            raise SystemExit("ported payload still carries %r" % bad[:70])
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", default="worker/madrid-live.deployed")
    ap.add_argument("--out", dest="dst", default="worker/madrid-live.deployed")
    a = ap.parse_args(argv)
    with open(a.src, encoding="utf-8", newline="") as f:
        text = f.read()
    before = hashlib.sha256(text.encode("utf-8")).hexdigest()
    out = port(text)
    after = hashlib.sha256(out.encode("utf-8")).hexdigest()
    if before == after:
        raise SystemExit("nothing changed - the payload already carries the port")
    with open(a.dst, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    print("in  %s  %s" % (a.src, before))
    print("out %s  %s" % (a.dst, after))
    print("%d edits applied, %d required present, %d forbidden absent" % (len(EDITS), len(REQUIRED), len(FORBIDDEN)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
