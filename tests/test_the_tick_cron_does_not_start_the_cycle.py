#!/usr/bin/env python3
"""The five-minute cron runs the x wire and nothing else.

2026-12-11 (parent 18:22): the worker had no cron trigger at all, so the tick the x-wire patch rides never fired and
x_wire_status.json stayed not_written_yet. A */5 trigger was the cheapest wiring, on one condition: it may not start
the cycle. The scheduled handler starts the cycle first and ticks second, so a */5 cron added as it stood would have
run do/start every five minutes - the cycle cadence doubled for a news wire.

This runs the real handler out of the committed payload in node and counts what it called. Not a comment and not a
grep: the handler is executed, and `do/start` is counted.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(HERE, 'worker', 'madrid-live.deployed')

HARNESS = '''
const calls=[];
globalThis.fetch=(u)=>{calls.push(String(u));return Promise.resolve({ok:true,status:200,text:async()=>'<html></html>',url:String(u)})};
globalThis.caches={default:{match:async()=>undefined,put:async()=>{}}};
const waits=[];
const ctx={waitUntil:(p)=>{waits.push(p)}};
const env={PUBLISH_KEY:'k',
  HUB:{idFromName:()=>'id',get:()=>({fetch:(u)=>{calls.push('DO:'+String(u));return Promise.resolve({text:async()=>'{}',json:async()=>({})})}})},
  LIVE:{get:async()=>null,put:async()=>{}}};
const mod=await import(process.argv[3]);
mod.default.scheduled({cron:process.argv[2]||''},env,ctx);
await new Promise(r=>setTimeout(r,600));
const doStart=calls.filter(c=>c.indexOf('do/start')>=0).length;
console.log(JSON.stringify({cron:process.argv[2]||'',calls:calls.length,do_start_calls:doStart}));
'''


def modules(dest):
    """Write every module in the committed payload to `dest`, the way the deploy reads them."""
    raw = open(PAYLOAD, 'rb').read()
    n = 0
    for part in re.split(rb'(?m)^--[0-9a-f]{20,}\r?\n', raw):
        mm = re.search(rb'name="([^"]+)"', part)
        if not mm:
            continue
        sep = b'\r\n\r\n' if b'\r\n\r\n' in part else b'\n\n'
        body = part.split(sep, 1)[1] if sep in part else b''
        body = re.sub(rb'(?m)^--[0-9a-f]{20,}--\r?\n?$', b'', body).rstrip(b'\r\n')
        if body.endswith(b'--'):
            body = body[:-2]
        with open(os.path.join(dest, mm.group(1).decode()), 'wb') as fh:
            fh.write(body)
        n += 1
    with open(os.path.join(dest, 'package.json'), 'w') as fh:
        fh.write('{"type":"module"}')
    return n


class TheTickCron(unittest.TestCase):
    def _run(self, cron):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertGreater(modules(tmp), 0, 'the payload has no modules to run')
            harness = os.path.join(tmp, 'harness.mjs')
            with open(harness, 'w') as fh:
                fh.write(HARNESS)
            out = subprocess.run([node, harness, cron, os.path.join(tmp, 'worker.js')],
                                 capture_output=True, text=True, timeout=180)
            if out.returncode != 0:
                self.fail('the handler did not run: %s' % (out.stderr or out.stdout)[-600:])
            return json.loads(out.stdout.strip().splitlines()[-1])

    def test_the_tick_cron_does_not_start_the_cycle(self):
        got = self._run('*/5 * * * *')
        self.assertEqual(got['do_start_calls'], 0,
                         'the */5 cron started the cycle: the cadence would double for a news wire')
        self.assertGreater(got['calls'], 0, 'the tick cron has to do the tick')

    def test_any_other_cron_still_starts_the_cycle(self):
        got = self._run('0 * * * *')
        self.assertEqual(got['do_start_calls'], 1, 'the cycle path must be untouched by the tick guard')


if __name__ == '__main__':
    unittest.main()
