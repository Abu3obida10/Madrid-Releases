"""Every writer of channels_frequencies.json goes through save_feed, so its stamps cannot disagree.

Owner 2026-12-13: the served registry carried `updated` at 2026-12-12T21:42:08Z and `updated_at` at
2026-12-12T20:30:00Z in the same document. `save_feed` moves every stamp name a file carries in one call, so that
shape cannot come from it: `scripts/register_discovered_channels.py` wrote the file with `json.dump` and set
`updated` by hand, and the commit that added `mvamos` (M+ Vamos, first_seen 2026-12-12T21:42:08Z - the same instant
`updated` took) is the write that produced it.

Two checks, both static, both cheap:
* a script that opens the registry for writing must call `save_feed`;
* a script that touches the registry must not set a stamp field by hand.

This is a guard against the next writer, not a proof about this one: it reads the tree, not the served file.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

REGISTRY_NAMES = ('channels_frequencies.json', 'REGISTRY', 'registry', 'FREQ')
STAMP_NAMES = ('updated', 'updated_at', 'content_updated_at', 'last_read_at')
WRITE_OPEN = re.compile(r"open\(\s*(?:[A-Za-z_][\w.]*|os\.path\.join\([^)]*\))\s*,\s*['\"]w", re.S)


def _scripts():
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith('.py'):
            continue
        path = os.path.join(SCRIPTS, name)
        try:
            yield name, open(path, encoding='utf-8').read()
        except OSError:
            continue


def _mentions_registry(text):
    return any(n in text for n in REGISTRY_NAMES)


def _registry_targets(text):
    """The names this file binds to the registry path: `X = ... 'channels_frequencies.json'` and its default args."""
    out = set()
    for m in re.finditer(r"([A-Za-z_][\w.]*)\s*=\s*(?:os\.path\.join\([^)]*)?['\"]channels_frequencies\.json['\"]", text):
        out.add(m.group(1).split('.')[-1])
    for m in re.finditer(r"add_argument\([^)]*default\s*=\s*([A-Za-z_][\w.]*)", text):
        out.add(m.group(1).split('.')[-1])
    return out


def _writes_registry(text):
    """True when the file opens the registry itself for writing.

    A window around a bare `open(..., 'w')` is not enough: it flagged `build_match_sat_verified.py`, which writes
    `channel_alias_ar.json` in a file that merely reads the registry. The target has to be a name this file binds
    to the registry path, so the check follows the binding instead of the neighbourhood.
    """
    if not _mentions_registry(text):
        return False
    targets = _registry_targets(text) | {'REGISTRY', 'registry', 'FREQ'}
    for m in WRITE_OPEN.finditer(text):
        head = text[max(0, m.start() - 60):m.start() + 60]
        for t in targets:
            if re.search(r"open\(\s*(?:[\w.]+\.)?%s\s*," % re.escape(t), head):
                return True
    return False


def _stamps_by_hand(text):
    """A stamp field assigned a value the writer produced itself, not one save_feed returned."""
    out = []
    for name in STAMP_NAMES:
        for pat in (r"\[\s*['\"]%s['\"]\s*\]\s*=" % name, r"\.setdefault\(\s*['\"]%s['\"]" % name):
            for m in re.finditer(pat, text):
                line = text[:m.start()].count('\n') + 1
                out.append((name, line))
    return out


class EveryRegistryWriterUsesSaveFeed(unittest.TestCase):

    def test_no_script_writes_the_registry_without_save_feed(self):
        offenders = []
        for name, text in _scripts():
            if name == 'feed_stamp.py':
                continue
            if _writes_registry(text) and 'save_feed' not in text:
                offenders.append(name)
        self.assertEqual(offenders, [], 'these write channels_frequencies.json without save_feed: %s' % offenders)

    def test_the_guard_sees_the_write_that_caused_this(self):
        """The check has to fail on the shape that produced the defect, or it is decoration."""
        bad = ("REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')\n"
               "doc['updated'] = dt.datetime.now(dt.timezone.utc).isoformat()\n"
               "json.dump(doc, open(a.registry, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)\n")
        self.assertTrue(_writes_registry(bad))
        self.assertFalse('save_feed' in bad)
        self.assertTrue(_stamps_by_hand(bad))

    def test_the_guard_passes_the_fixed_shape(self):
        good = ("from feed_stamp import save_feed\n"
                "save_feed(a.registry, doc)\n")
        self.assertFalse(_writes_registry(good))
        self.assertFalse(_stamps_by_hand(good))


if __name__ == '__main__':
    unittest.main()
