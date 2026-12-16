#!/usr/bin/env python3
"""python3 tests/test_guard_no_new_parse_on_the_serve_path.py"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("guard", ROOT / "scripts" / "guard_no_new_parse_on_the_serve_path.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

BASE = """
async function __lvLoad(env, file) { const v = await env.LIVE.get(file); return JSON.parse(v); }
async function __lvCycle(env) { return null; }
async function __lvRepoPassthrough(env, file) { return new Response('x'); }
async function __ghRaw0(file) { return null; }
"""

NEW_SITE = """
async function __lvLoad(env, file) { const v = await env.LIVE.get(file); return JSON.parse(v); }
async function __lvCycle(env) { return null; }
async function __lvRepoPassthrough(env, file) {
  const t = await (await fetch(file)).text();
  return Object.keys(JSON.parse(t)).length;
}
async function __ghRaw0(file) { return null; }
"""

RENAMED = "function nothingHere() { return 1; }"


class TheRatchet(unittest.TestCase):
    def test_the_baseline_passes(self):
        n, fns, problems, notes = guard.check(BASE)
        self.assertEqual(problems, [])
        self.assertEqual(n, 1)
        self.assertTrue(any("known site gone" in x for x in notes), "a missing known site is a note, not a failure")

    def test_a_new_parse_site_fails_and_names_the_function(self):
        n, fns, problems, notes = guard.check(NEW_SITE)
        self.assertEqual(len(problems), 1)
        self.assertIn("__lvRepoPassthrough", problems[0])
        self.assertIn("NEW parse site", problems[0])

    def test_a_renamed_layer_fails_loudly(self):
        n, fns, problems, notes = guard.check(RENAMED)
        self.assertEqual(fns, 0)
        self.assertTrue(any("floor is" in p for p in problems))

    def test_removing_a_site_is_not_a_failure(self):
        n, fns, problems, notes = guard.check(BASE.replace("return JSON.parse(v);", "return v;"))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
