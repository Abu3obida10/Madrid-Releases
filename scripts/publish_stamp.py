#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Deprecated shim. The rule lives in scripts/feed_stamp.py.

Owner 2026-12-07: this module used to own a second definition of "the bytes changed, so the stamp moves", and its
touch() set updated_at to the clock on every write. That moves the marker when nothing changed, which is the same lie
in the other direction as a frozen stamp, and two definitions is how both directions happened. There is one rule now:
feed_stamp.save_feed(). This file exports that rule and nothing else; it stamps nothing by itself.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from feed_stamp import now_z, save_feed as save  # noqa: E402,F401  (re-export: one rule, one place)
