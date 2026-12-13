"""The repository's single unittest test-collection policy.

Every runner and collector gate must use RepoTestLoader from this module; do not write a second
loader or collector. The repo keeps
unittest.TestCase methods, while pytest also accepts module-level `test_*` functions. This
loader adapts simple plain functions into unittest methods without replacing unittest as the
runner. It must fail loudly on unsupported required fixtures or async functions rather than
quietly omit a declared test.
"""
import inspect
import tempfile
import unittest
from pathlib import Path


def _module_function_method(function, module_name):
    def run_module_function(self):
        params = inspect.signature(function).parameters
        required = [p.name for p in params.values()
                    if p.default is inspect.Parameter.empty
                    and p.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                   inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                   inspect.Parameter.KEYWORD_ONLY)]
        unsupported = [name for name in required if name != 'tmp_path']
        if unsupported:
            self.fail('module-level test needs unsupported fixture arguments: %s' % ', '.join(unsupported))
        if inspect.iscoroutinefunction(function):
            self.fail('async module-level tests are not supported by this unittest runner')
        if 'tmp_path' not in required:
            function()
            return
        with tempfile.TemporaryDirectory() as temporary_directory:
            function(tmp_path=Path(temporary_directory))

    run_module_function.__name__ = function.__name__
    run_module_function.__qualname__ = function.__name__
    run_module_function.__module__ = module_name
    run_module_function.__gate_test_id__ = module_name + '.' + function.__name__
    return run_module_function


def canonical_test_id(test):
    """Identity of the test's original declaration, not its inherited execution copy."""
    method = getattr(test, test._testMethodName)
    function = getattr(method, '__func__', method)
    explicit = getattr(function, '__gate_test_id__', None)
    if explicit:
        return explicit
    return '%s.%s' % (function.__module__, function.__qualname__)


class RepoTestLoader(unittest.TestLoader):
    """Default unittest collection plus plain module-level test functions."""

    def loadTestsFromModule(self, module, pattern=None):
        suite = super().loadTestsFromModule(module, pattern)
        if pattern is not None:
            return suite
        functions = [value for name, value in vars(module).items()
                     if name.startswith(self.testMethodPrefix)
                     and inspect.isfunction(value)
                     and value.__module__ == module.__name__]
        if not functions:
            return suite
        attrs = {'__module__': module.__name__}
        for function in functions:
            attrs[function.__name__] = _module_function_method(function, module.__name__)
        wrapper = type('_ModuleLevelTests', (unittest.TestCase,), attrs)
        suite.addTests(self.loadTestsFromTestCase(wrapper))
        return suite
