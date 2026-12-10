"""Every script that calls the one attempt record must bind the name it calls.

2026-12-11: commit 14270adf added `write_attempt`, `record_refusal` and `nonnull`
calls to builders and did not add the imports. `build_match_stats.py` and
`build_match_scorers.py` could not write their files at all - match_stats.json
stood at 09:36Z and match_scorers.json at 21:59Z - and nothing said so, because
the suite was already red and nobody read it. `build_match_center.py` could write
but raised NameError instead of recording the refusal.

This is the guard for that: a name the module calls has to be bound in the scope
that calls it. The check reads the parsed tree, not the text, so a name in a
comment or a docstring is not a call; a call inside a function resolves against
that function's own bindings and then the module's; and a nested function is
resolved in its own scope, not its parent's.
"""
import ast
import glob
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

WATCHED = {'write_attempt', 'record_refusal', 'nonnull'}


def _scope_nodes(scope):
    """Nodes in this scope only: a nested def's body belongs to its own scope."""
    stack = list(getattr(scope, 'body', [scope]))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _bindings(scope, into):
    for node in _scope_nodes(scope):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                into.add((alias.asname or alias.name).split('.')[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            into.add(node.name)
            if not isinstance(node, ast.ClassDef):
                for arg in _args_of(node):
                    into.add(arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            into.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            into.add(node.name)
    return into


def _args_of(func):
    out = []
    for arg in list(func.args.args) + list(func.args.kwonlyargs) + list(func.args.posonlyargs):
        out.append(arg.arg)
    for extra in (func.args.vararg, func.args.kwarg):
        if extra is not None:
            out.append(extra.arg)
    return out


def _calls(scope):
    for node in _scope_nodes(scope):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in WATCHED:
                yield node.func.id, node.lineno


def _nested(scope):
    for node in _scope_nodes(scope):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node


def unbound_calls(path):
    """(name, line) for every watched call whose name is bound nowhere visible."""
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), path)

    module_bindings = _bindings(tree, set())
    out = [(name, line) for name, line in _calls(tree) if name not in module_bindings]

    todo = [(func, set(module_bindings)) for func in _nested(tree)]
    while todo:
        func, outer = todo.pop()
        visible = _bindings(func, set(outer))
        out.extend((name, line) for name, line in _calls(func) if name not in visible)
        todo.extend((inner, set(visible)) for inner in _nested(func))
    return sorted(set(out))


class ANameACallIsBound(unittest.TestCase):
    def test_every_script_that_calls_the_attempt_record_binds_it(self):
        broken = {}
        for path in sorted(glob.glob(os.path.join(SCRIPTS, '*.py'))):
            missing = unbound_calls(path)
            if missing:
                broken[os.path.relpath(path, ROOT)] = missing
        self.assertEqual(broken, {},
                         'a script calls a name it never binds: %s' % broken)

    def _check(self, source):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False, encoding='utf-8') as fh:
            fh.write(source)
            path = fh.name
        try:
            return unbound_calls(path)
        finally:
            os.unlink(path)

    def test_a_docstring_and_a_comment_are_not_calls(self):
        self.assertEqual(self._check('"""write_attempt(x) is described here."""\n'), [])
        self.assertEqual(self._check('# write_attempt(x) later\n'), [])

    def test_a_local_import_binds_the_name_for_that_function(self):
        self.assertEqual(self._check(
            'def go():\n    from write_attempt import write_attempt\n    write_attempt(1)\n'), [])

    def test_a_module_import_binds_it_for_a_function_that_has_none(self):
        self.assertEqual(self._check(
            'from write_attempt import write_attempt\n\ndef go():\n    write_attempt(1)\n'), [])

    def test_a_call_after_the_import_is_still_a_call_with_no_binding(self):
        self.assertEqual(self._check('def go():\n    write_attempt(1)\n'),
                         [('write_attempt', 2)])

    def test_a_nested_function_sees_its_parents_import(self):
        self.assertEqual(self._check(
            'def outer():\n    from write_attempt import write_attempt\n'
            '    def inner():\n        write_attempt(1)\n    inner()\n'), [])

    def test_a_nested_function_with_no_import_anywhere_is_reported(self):
        self.assertEqual(self._check(
            'def outer():\n    def inner():\n        write_attempt(1)\n    inner()\n'),
            [('write_attempt', 3)])

    def test_a_recursive_nested_helper_is_bound_by_its_own_name(self):
        self.assertEqual(self._check(
            'def outer():\n    def nonnull(o):\n        return nonnull(o)\n    return nonnull(1)\n'), [])


if __name__ == '__main__':
    unittest.main()
