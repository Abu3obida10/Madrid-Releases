#!/usr/bin/env python3
"""Every `person_name.<name>` a script calls is a name the module defines.

Owner 2026-12-16 (parent 12:32 Cairo). `refresh-channels-30` #506 failed at `build_broadcasts.py:253` with
`AttributeError: module 'person_name' has no attribute 'same_person'`. The one matcher was renamed to
`same_name` in 621403fec and two call sites kept the old name: nothing imported them at test time, and the
error only appears on the code path that calls it, so the lane that feeds the channel list went red and the
feed stood still for 90 minutes.

The rule: an attribute access on the module is checked against the module, so a rename that misses a call
site fails in the suite instead of in the lane.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import person_name  # noqa: E402


def calls_to_the_module(path):
    """(attribute name, line) for every `person_name.<attr>` (or its import alias) in one file."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "person_name":
                    aliases.add(a.asname or "person_name")
        elif isinstance(node, ast.ImportFrom) and node.module == "person_name":
            for a in node.names:
                if a.name == "person_name":
                    aliases.add(a.asname or "person_name")
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
            out.append((node.attr, node.lineno))
    return out


class ThePersonMatcherIsCalledByName(unittest.TestCase):
    def test_every_attribute_a_script_asks_for_is_defined(self):
        missing = []
        for name in sorted(os.listdir(os.path.join(ROOT, "scripts"))):
            if not name.endswith(".py"):
                continue
            path = os.path.join(ROOT, "scripts", name)
            for attr, line in calls_to_the_module(path):
                if not hasattr(person_name, attr):
                    missing.append("scripts/%s:%d calls person_name.%s, which the module does not define"
                                   % (name, line, attr))
        self.assertEqual([], missing, "a script calls a name the one person matcher does not have")

    def test_the_matcher_the_lanes_call_is_the_one_defined(self):
        self.assertTrue(hasattr(person_name, "same_name"))
        self.assertFalse(hasattr(person_name, "same_person"),
                         "same_person is back: two matchers for one question is the defect this module closes")


if __name__ == "__main__":
    unittest.main()
