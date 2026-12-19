# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Take a function out of the worker payload by name, so a test can run the code that ships.

Owner 2026-12-16 18:35 (parent): the payload-reading tests cut their block out of worker/madrid-live.deployed by an
exact source string, and the approved refactor that moved the pace count into `__liveRowCensus` left them running
half a function: `new Function` threw "ReferenceError: __liveRowCensus is not defined" and the rotation harness got a
parse error. The owner's decision was to fix the extraction rather than list the tests as known failures, with the
conditions this module keeps:

  * one extractor, here, shared by every test that needs it - not one per test;
  * it raises when the function is not in the source. It never returns an empty string: an empty block makes a test
    pass while measuring nothing, which is the defect class this repo keeps closing;
  * the helpers the function calls come with it, and a missing `__helper` raises instead of running the function
    without it;
  * braces are counted on a masked copy of the source - comments, strings, template literals and regex literals are
    blanked first - so a `{` inside a string or a comment cannot move the end of the slice.
"""

import re

FUNCTION = re.compile(r'\bfunction\s+([A-Za-z_$][\w$]*)\s*\(')
# a class method or an object method: `  name(args){` on its own line, optional `async`
METHOD = re.compile(r'(?m)^(\s*)((?:async\s+)?)([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*\{')
CALL = re.compile(r'([A-Za-z_$][\w$]*)\s*\(')
DECL = re.compile(r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=')
USE = re.compile(r'([A-Za-z_$][\w$]*)')
INTERNAL = re.compile(r'^__[A-Za-z][\w$]*$')


class FunctionNotFound(LookupError):
    """The named function is not in this source. Raised, never returned as an empty string."""


class BlockNotFound(LookupError):
    """A marker a test asked for is not in this source."""


def mask(source):
    """The source with every comment and literal body blanked to spaces, the same length, so braces count for real.

    Line comments, block comments, single and double quoted strings, template literals (including the code inside
    `${}`) and regex literals are all blanked. The delimiters stay, so offsets line up with the original.
    """
    out = list(source)
    n = len(source)
    i = 0
    stack = ['code']
    # depth of `{` inside each `${ ... }` a template opened, so the `}` that ends the substitution returns to the
    # template instead of being counted as part of a block. Without it, `${a ? '}' : '}'}` swallowed the rest of
    # the file and a function defined after it was "not in this source".
    subst_depth = []
    prev_significant = ''

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] != '\n':
                out[k] = ' '

    while i < n:
        ctx = stack[-1]
        ch = source[i]
        if ctx == 'code':
            if ch == '/' and i + 1 < n and source[i + 1] == '/':
                j = source.find('\n', i)
                j = n if j < 0 else j
                blank(i, j)
                i = j
                continue
            if ch == '/' and i + 1 < n and source[i + 1] == '*':
                j = source.find('*/', i + 2)
                j = n if j < 0 else j + 2
                blank(i, j)
                i = j
                continue
            if ch in '"\'`':
                stack.append('template' if ch == '`' else ('single' if ch == "'" else 'double'))
                i += 1
                continue
            if ch == '/' and prev_significant in ('', '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '>'):
                stack.append('regex')
                i += 1
                continue
            if ch == '{' and subst_depth:
                subst_depth[-1] += 1
            elif ch == '}' and subst_depth:
                if subst_depth[-1] == 0:
                    subst_depth.pop()
                    stack.pop()
                    i += 1
                    continue
                subst_depth[-1] -= 1
            if ch not in ' \t\r\n':
                prev_significant = ch
            i += 1
            continue
        if ctx in ('single', 'double'):
            end = '"' if ctx == 'double' else "'"
            if ch == '\\':
                blank(i, i + 2)
                i += 2
                continue
            if ch == end:
                stack.pop()
                i += 1
                prev_significant = 'x'
                continue
            blank(i, i + 1)
            i += 1
            continue
        if ctx == 'template':
            if ch == '\\':
                blank(i, i + 2)
                i += 2
                continue
            if ch == '`':
                stack.pop()
                i += 1
                prev_significant = 'x'
                continue
            if ch == '$' and i + 1 < n and source[i + 1] == '{':
                stack.append('code')
                subst_depth.append(0)
                i += 2
                continue
            blank(i, i + 1)
            i += 1
            continue
        if ctx == 'regex':
            if ch == '\\':
                blank(i, i + 2)
                i += 2
                continue
            if ch == '/':
                stack.pop()
                i += 1
                prev_significant = 'x'
                continue
            if ch == '\n':
                stack.pop()
                i += 1
                continue
            blank(i, i + 1)
            i += 1
            continue
    return ''.join(out)


def _closing_brace(masked, open_index):
    depth = 0
    for k in range(open_index, len(masked)):
        if masked[k] == '{':
            depth += 1
        elif masked[k] == '}':
            depth -= 1
            if depth == 0:
                return k
    return -1


def extract_function(source, name, _masked=None):
    """The whole `function <name>(...) { ... }` text, from the keyword to the brace that closes it."""
    masked = _masked if _masked is not None else mask(source)
    for m in FUNCTION.finditer(masked):
        if m.group(1) != name:
            continue
        open_index = masked.find('{', m.end())
        if open_index < 0:
            raise FunctionNotFound('%s has no body in this source' % name)
        close_index = _closing_brace(masked, open_index)
        if close_index < 0:
            raise FunctionNotFound('%s is not closed in this source' % name)
        return source[m.start():close_index + 1]
    raise FunctionNotFound('no `function %s(` in this source' % name)


def extract_method(source, name, _masked=None):
    """A class or object method body by name: `name(args) { ... }` from the name to its closing brace.

    Owner 2026-12-16 19:00 (parent): the rotation block lives inside `detailCands(t)` and reads that method's own
    locals (`per`, `liveTop`) and the object's state (`this.st`, `this.dt`). Cutting the tail out and calling it with
    three arguments ran half a method - the parent's rule is that a block reading its neighbours is cut with them.
    """
    masked = _masked if _masked is not None else mask(source)
    for m in METHOD.finditer(masked):
        if m.group(3) != name:
            continue
        open_index = m.end() - 1
        close_index = _closing_brace(masked, open_index)
        if close_index < 0:
            raise FunctionNotFound('%s is not closed in this source' % name)
        return source[m.start(3):close_index + 1]
    raise FunctionNotFound('no method `%s(` in this source' % name)


def defined_names(source):
    return {m.group(1) for m in FUNCTION.finditer(mask(source))}


def _statement_end(masked, start):
    """The `;` that ends a declaration, counting brackets so an object or array literal does not end it early."""
    depth = 0
    for k in range(start, len(masked)):
        ch = masked[k]
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == ';' and depth <= 0:
            return k
    return -1


def extract_declaration(source, name, _masked=None):
    """A top-level `const/let/var <name> = ...;` by name, or FunctionNotFound.

    Owner 2026-12-16 18:50: `__liveRowCensus` calls `__normStatus`, which reads `__STATUS_ALIAS` - a constant, not a
    function - so pulling the called functions alone still left the slice throwing `__STATUS_ALIAS is not defined`.
    A constant a shipped function reads is part of the code that ships. The payload does not prefix every one of them
    (`LIVE_WINDOW_MIN` has no `__`), so any name the source declares is sliceable, not only the `__` ones.
    """
    masked = _masked if _masked is not None else mask(source)
    for m in DECL.finditer(masked):
        if m.group(1) != name:
            continue
        end = _statement_end(masked, m.end())
        if end < 0:
            raise FunctionNotFound('%s has no end in this source' % name)
        return source[m.start():end + 1]
    raise FunctionNotFound('no `const/let/var %s =` in this source' % name)


def extract_with_helpers(source, name, _seen=None, _cache=None, supplied=()):
    """The function plus every function and constant in this source it reads, dependencies first, so the slice runs alone.

    Owner 2026-12-16 18:52: masking the payload once per recursive call took 32.5 s for one slice on a 500 KB file -
    the mask is computed once per call now and carried down.

    `supplied` names what the caller provides at run time (`st`, `__nowMs` in the pace harness): a name in it is never
    pulled, because pulling the payload's own `let st` collides with the parameter the harness already passes.
    """
    seen = set() if _seen is None else _seen
    if _cache is None:
        masked_all = mask(source)
        spans = []
        for fm in FUNCTION.finditer(masked_all):
            ob = masked_all.find('{', fm.end())
            cb = _closing_brace(masked_all, ob) if ob >= 0 else -1
            if cb > ob:
                spans.append((fm.start(), cb))
        # Owner 2026-12-16 18:54: a local `const A` inside two different functions was pulled twice and the slice would
        # not parse ("Identifier 'A' has already been declared"). Only a declaration outside every function body is
        # part of the module's own code; the rest belong to the functions that already carry them.
        def _top_level(pos):
            # module-level means: not inside any function body AND starting a line. A `const a` inside an arrow
            # function is neither, and pulling it collided with another function's `const a`.
            if any(a <= pos <= b for a, b in spans):
                return False
            return pos == 0 or masked_all[pos - 1] == '\n'
        _cache = {
            'masked': masked_all,
            'defined': {m.group(1) for m in FUNCTION.finditer(masked_all)},
            'declared': {m.group(1) for m in DECL.finditer(masked_all)
                         if _top_level(m.start())},
        }
    if name in seen:
        return ''
    seen.add(name)
    if name in supplied:
        return ''
    try:
        body = extract_function(source, name, _cache['masked'])
    except FunctionNotFound:
        body = extract_declaration(source, name, _cache['masked'])
    defined = _cache['defined']
    masked_body = mask(body)
    called = {m.group(1) for m in CALL.finditer(masked_body)}
    used = {m.group(1) for m in USE.finditer(masked_body)}
    declared = _cache['declared']
    helpers = []
    for callee in sorted(called - {name}):
        if callee in defined or callee in declared:
            helpers.append(extract_with_helpers(source, callee, seen, _cache, supplied))
        elif INTERNAL.match(callee):
            raise FunctionNotFound('%s calls %s and this source does not define it' % (name, callee))
    for ref in sorted((used - called) - {name}):
        if ref in defined or ref in declared:
            helpers.append(extract_with_helpers(source, ref, seen, _cache, supplied))
    return '\n'.join([h for h in helpers if h] + [body])


def helpers_for(source, body, supplied=()):
    """Every top-level function and constant this body reads, dependencies first. Raises on a missing `__helper`."""
    masked_all = mask(source)
    spans = []
    for fm in FUNCTION.finditer(masked_all):
        ob = masked_all.find('{', fm.end())
        cb = _closing_brace(masked_all, ob) if ob >= 0 else -1
        if cb > ob:
            spans.append((fm.start(), cb))

    def _top_level(pos):
        if any(a <= pos <= b for a, b in spans):
            return False
        return pos == 0 or masked_all[pos - 1] == '\n'

    cache = {
        'masked': masked_all,
        'defined': {m.group(1) for m in FUNCTION.finditer(masked_all)},
        'declared': {m.group(1) for m in DECL.finditer(masked_all) if _top_level(m.start())},
    }
    masked_body = mask(body)
    called = {m.group(1) for m in CALL.finditer(masked_body)}
    used = {m.group(1) for m in USE.finditer(masked_body)}
    parts, seen = [], set(supplied)
    for ref in sorted(called | used):
        if ref in seen or ref not in (cache['defined'] | cache['declared']):
            continue
        # the callee records `ref` in `seen` itself; adding it here made the callee return '' at once
        parts.append(extract_with_helpers(source, ref, seen, cache, supplied))
    for ref in sorted(called - (cache['defined'] | cache['declared'])):
        if INTERNAL.match(ref) and ref not in supplied:
            raise FunctionNotFound('this body calls %s and this source does not define it' % ref)
    return '\n'.join([x for x in parts if x])


def extract_between(source, start_marker, end_marker):
    """The text from `start_marker` through `end_marker`, both included. Raises when either is missing."""
    start = source.find(start_marker)
    if start < 0:
        raise BlockNotFound('start marker not in this source: %r' % start_marker[:60])
    end = source.find(end_marker, start)
    if end < 0:
        raise BlockNotFound('end marker not in this source: %r' % end_marker[:60])
    return source[start:end + len(end_marker)]
