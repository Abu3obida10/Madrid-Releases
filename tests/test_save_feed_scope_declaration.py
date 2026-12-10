"""A write to a file that carries a scope record has to say what it did to the scope.

Owner 2026-12-10 (parent 15:14): `match_channels.json` had thirteen writers and one comment claiming it had one.
A comment is not a rule, so the rule moved to the function that writes the file: `save_feed` refuses a write to a
paired file that does not declare its scope, and the record beside the file moves on every write - otherwise a
cycle that dropped nothing writes the file without its record and the commit looks like a silent drop.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402


def _record(tmp):
    with open(os.path.join(tmp, 'data', 'scope_dropped_channels.json'), encoding='utf-8') as f:
        return json.load(f)


class TheDeclarationIsRequired(unittest.TestCase):
    def test_a_write_without_a_declaration_is_refused_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_channels.json')
            with self.assertRaises(ValueError) as ctx:
                feed_stamp.save_feed(path, {'matches': []})
            self.assertIn('match_channels.json', str(ctx.exception))
            self.assertFalse(os.path.exists(path), 'a refused write left a file behind')

    def test_a_file_with_no_record_needs_no_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_center.json')
            changed, stamp = feed_stamp.save_feed(path, {'matches': []})
            self.assertTrue(changed)
            self.assertTrue(stamp)
            self.assertTrue(os.path.exists(path))


class TheTwoDeclarations(unittest.TestCase):
    def _seed(self, tmp):
        os.makedirs(os.path.join(tmp, 'data'), exist_ok=True)
        with open(os.path.join(tmp, 'data', 'scope_dropped_channels.json'), 'w', encoding='utf-8') as f:
            json.dump({'schema': 1, 'generated_at': '2026-12-10T11:41:48Z', 'note': 'kept',
                       'rows': [{'match_key': 'a|b', 'reason': 'out_of_scope_34'}]}, f)

    def test_a_writer_that_merged_writes_the_rows_it_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._seed(tmp)
            feed_stamp.save_feed(os.path.join(tmp, 'match_channels.json'), {'matches': []},
                                 scope={'merged': True, 'by': 'channel_merge',
                                        'dropped': [{'match_key': 'c|d', 'reason': 'out_of_scope_34'}]})
            rec = _record(tmp)
            self.assertEqual([r['match_key'] for r in rec['rows']], ['c|d'])
            self.assertEqual(rec['last_write']['by'], 'channel_merge')
            self.assertEqual(rec['last_write']['dropped_by_this_write'], 1)
            self.assertEqual(rec['note'], 'kept', 'the record note is not the writer\'s to drop')

    def test_a_quiet_cycle_leaves_the_last_record_standing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._seed(tmp)
            before = _record(tmp)
            feed_stamp.save_feed(os.path.join(tmp, 'match_channels.json'), {'matches': []},
                                 scope={'merged': True, 'by': 'channel_merge', 'dropped': []})
            rec = _record(tmp)
            self.assertEqual(rec['rows'], before['rows'], 'a cycle that dropped nothing erased the record')
            self.assertEqual(rec['generated_at'], before['generated_at'])
            self.assertEqual(rec['last_write']['dropped_by_this_write'], 0)
            self.assertTrue(rec['last_write']['merged'])

    def test_a_writer_that_did_not_touch_the_scope_carries_the_record_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._seed(tmp)
            before = _record(tmp)
            changed, _stamp = feed_stamp.save_feed(
                os.path.join(tmp, 'match_channels.json'), {'matches': [{'match_key': 'a|b'}]},
                scope={'merged': False, 'by': 'resolve_channel_ids'})
            self.assertTrue(changed)
            rec = _record(tmp)
            self.assertEqual(rec['rows'], before['rows'])
            self.assertFalse(rec['last_write']['merged'])
            self.assertEqual(rec['last_write']['by'], 'resolve_channel_ids')


class EveryWriterDeclares(unittest.TestCase):
    """A fourteenth writer cannot skip the declaration by not knowing about it: it has to reach the file, and
    `save_feed` refuses a write to a paired file that says nothing about the scope. This is the static half - no
    script reaches the file with a raw dump, and every `save_feed` call on it declares."""

    def _scripts(self):
        d = os.path.join(ROOT, 'scripts')
        for name in sorted(os.listdir(d)):
            if name.endswith('.py'):
                with open(os.path.join(d, name), encoding='utf-8') as f:
                    yield name, f.read()

    @staticmethod
    def _names_in(scope_node):
        """The expressions that hold the channels path *in this scope*: a name assigned a literal, a tuple entry, or
        an argparse `--channels` default. Scope matters: `sat_feeds.py` reads the channels file into a local `p` and
        writes a different feed through the same name in another function."""
        import ast
        names = set()
        for node in ast.walk(scope_node):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                if getattr(node, 'value', None) is None:
                    continue
                if 'match_channels.json' not in ast.unparse(node.value):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for tg in targets:
                    names.add(ast.unparse(tg))
            elif isinstance(node, ast.Call):
                if not ast.unparse(node.func).endswith('add_argument'):
                    continue
                if 'match_channels.json' not in ast.unparse(node):
                    continue
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith('--'):
                        names.add('<namespace>.' + a.value.lstrip('-'))
        return names

    @classmethod
    def _names_for(cls, tree, node):
        import ast
        parents = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent
        names = set()
        scope = None
        cur = node
        while cur in parents:
            cur = parents[cur]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                scope = cur
                break
        if scope is None:
            return cls._names_in(tree)
        names |= cls._names_in(scope)
        # a module-level constant is visible inside the function too
        for stmt in tree.body:
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                if getattr(stmt, 'value', None) is None:
                    continue
                if 'match_channels.json' in ast.unparse(stmt.value):
                    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                    names |= {ast.unparse(tg) for tg in targets}
        return names

    @classmethod
    def _is_channels(cls, expr, names):
        if expr in names:
            return True
        for n in names:
            if n.startswith('<namespace>.') and expr.endswith('.' + n.split('.')[-1]):
                return True
        return False

    def test_no_script_writes_the_channels_file_with_a_raw_dump(self):
        import ast
        bad = []
        for name, text in self._scripts():
            if 'match_channels.json' not in text:
                continue
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or len(node.args) < 2:
                    continue
                if not ast.unparse(node.func).endswith('json.dump'):
                    continue
                target = node.args[1]
                if not (isinstance(target, ast.Call) and ast.unparse(target.func).endswith('open')):
                    continue
                if self._is_channels(ast.unparse(target.args[0]), self._names_for(tree, node)):
                    bad.append('%s:%d json.dump(open(%s))' % (name, node.lineno,
                                                               ast.unparse(target.args[0])))
        self.assertEqual(bad, [], 'a raw json.dump writes the channels file without moving its record: %s' % bad)

    def test_no_save_feed_call_on_the_channels_file_omits_the_scope(self):
        import ast
        bad = []
        for name, text in self._scripts():
            if 'match_channels.json' not in text:
                continue
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fname = getattr(node.func, 'attr', None) or getattr(node.func, 'id', None)
                if fname not in ('save_feed', '_save_feed'):
                    continue
                if not self._is_channels(ast.unparse(node.args[0]), self._names_for(tree, node)):
                    continue
                declared = any(k.arg == 'scope' or 'scope_for' in ast.unparse(k.value)
                               for k in node.keywords)
                if not declared:
                    bad.append('%s:%d save_feed(%s) without scope' % (name, node.lineno,
                                                                      ast.unparse(node.args[0])))
        self.assertEqual(bad, [], 'writers of the channels file must declare their scope: %s' % bad)


if __name__ == '__main__':
    unittest.main()
