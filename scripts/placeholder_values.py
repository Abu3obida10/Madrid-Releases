#!/usr/bin/env python3
"""A placeholder is not a value.

Owner 2026-12-09 (parent 19:05): eight rows on tomorrow's list carried «غير مدرج» in the commentator field and
it was counted as a name in a report, and nine rows in the served `match_center.json` carry the same word in
`commentator_ar` right now. The shape is always the same: a source prints a word where a value would go, the
word is a sentence about absence, and every counter downstream reads it as data - a match with a commentator,
a filled field, a covered fixture.

One barrier, one list. A field that reads as a placeholder becomes `None`, and `None` is the only thing the
counters and the screen are allowed to treat as absent.

Two things live here, and they are one: the barrier that turns a word for absence into `None`, and the
record of every value it turned. A barrier that refuses silently can only be audited by reading the source
again, and a count of refusals with no reason tells a reader that something was refused and nothing about
whether the refusal was right. So each refusal is written with the word that caused it, the field it was
going to, the row it came from, and whether a later read of the same source can undo it.
"""
import json
import os
import re
from datetime import datetime, timezone

# the words sources print where a value would go. Matched on the whole value, or as the head of it, because a
# page that has nothing to say often says it and then carries the next block's label with it
# («غير مدرج المزيد معلومات اللقاء»).
PLACEHOLDER = re.compile(
    r'^\s*(?:'
    r'غير\s*مدرج|غير\s*معروف|غير\s*متاح|غير\s*محدد|غير\s*مذكور|لم\s*يعلن(?:\s*بعد)?|لم\s*يُعلن(?:\s*بعد)?'
    r'|لا\s*معلق|لا\s*يوجد|بدون\s*معلق|فارغ'
    r'|unknown|undefined|null|none|n/?a|tbd|tba|-|—|–'
    r')\s*(?:\s|$)',
    re.I,
)


# a source that says the value is not out yet has told us the field is empty TODAY, and the next read of the same
# page can carry the value: that refusal fixes itself. Every other placeholder is the source printing a word where
# a value goes - the same page prints it again, and only another source or a person can fill the field.
TRANSIENT = ('لم يعلن', 'لم يُعلن', 'tba', 'tbd')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# where the record goes. health/ is the gate's own record, not a published feed, and it is exempt from the
# regression guard that watches published json.
REFUSAL_FILE = os.path.join(ROOT, 'health', 'placeholder_refusals.json')

try:
    import fcntl
except ImportError:  # not Linux: the lock is a no-op, and the file is still written from one function only
    fcntl = None


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _lock(fh):
    if fcntl:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)


def _unlock(fh):
    if fcntl:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def refusal_reason(value):
    """(the word that refused it, `transient` or `permanent`, a sentence) or None when nothing was refused.

    An empty string is already nothing, so it is not a refusal: the record holds values a source printed where a
    value goes, and turning nothing into nothing loses no information to audit.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    m = PLACEHOLDER.match(text)
    if not m:
        return None
    word = m.group(0).strip()
    low = word.lower()
    if any(t in word or t in low for t in TRANSIENT):
        return (word, 'transient',
                'the source says the value is not out yet, so a later read of the same page can carry it')
    return (word, 'permanent',
            'the source printed a word for absence where a value goes; the same read prints it again, and only '
            'another source or a person can fill the field')


def _comparable(rows):
    """The refusals without their write time, so "the same refusals" can be compared."""
    return json.dumps([{k: v for k, v in (r or {}).items() if k != 'at'} for r in (rows or [])],
                      ensure_ascii=False, sort_keys=True)


def counts_of(rows):
    """The counts a reader needs first: how many, which kind, which field, which word, who refused them."""
    out = {'total': len(rows or []), 'transient': 0, 'permanent': 0,
           'by_field': {}, 'by_reason': {}, 'by_source': {}}
    for r in rows or []:
        if r.get('kind') in ('transient', 'permanent'):
            out[r['kind']] += 1
        for key, field in (('by_field', 'field'), ('by_reason', 'reason'), ('by_source', 'source')):
            out[key][r.get(field)] = out[key].get(r.get(field), 0) + 1
    return out


class RefusalLog:
    """Every value the barrier refused, and the one function that writes them.

    Two lanes refuse values: the centre build and the commentator job. They do not each open the file - a writer
    that reads, edits and saves on its own erases the other one's rows, and the last to save wins. Both call
    `flush()` on their own log: it takes the file's lock, reads the record, replaces only the rows this writer owns
    (`source` names the writer), and writes it back inside the same lock. One function, one lock, read-modify-write.
    """

    def __init__(self, writer='build_match_center'):
        self.writer = writer
        self._rows = []

    def reset(self):
        self._rows = []

    def record(self, value, field=None, match_key=None, lane=None):
        reason = refusal_reason(value)
        if not reason:
            return None
        word, kind, why = reason
        row = {'at': _now(), 'source': self.writer, 'lane': lane, 'match_key': match_key, 'field': field,
               'value': value, 'reason': word, 'kind': kind, 'why': why}
        self._rows.append(row)
        return row

    def rows(self):
        return list(self._rows)

    def counts(self):
        return counts_of(self._rows)

    def flush(self, path=None):
        """Write this writer's rows and return the path. A run that refused the same values leaves the file alone.

        The record is written even when this writer refused nothing: a record that only exists when something went
        wrong cannot tell "nothing was refused" from "nobody wrote the record", and the two read the same to anyone
        opening the folder. An unchanged set is not rewritten, because a file rewritten on every run commits on
        every run and says nothing new.
        """
        path = path or REFUSAL_FILE
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        with open(path, 'a+', encoding='utf-8') as fh:
            _lock(fh)
            try:
                fh.seek(0)
                raw = fh.read()
                try:
                    doc = json.loads(raw) if raw.strip() else {}
                except ValueError:
                    doc = {}
                if not isinstance(doc, dict):
                    doc = {}
                kept = [r for r in (doc.get('refusals') or []) if r.get('source') != self.writer]
                merged = kept + self._rows
                if raw.strip() and _comparable(doc.get('refusals')) == _comparable(merged):
                    return path
                body = {'schema': 1, 'generated_at': _now(), 'counts': counts_of(merged), 'refusals': merged}
                fh.seek(0)
                fh.truncate()
                json.dump(body, fh, ensure_ascii=False, indent=1, sort_keys=True)
                fh.write('\n')
                fh.flush()
                os.fsync(fh.fileno())
            finally:
                _unlock(fh)
        return path


REFUSALS = RefusalLog('build_match_center')


def refusals():
    return REFUSALS.rows()


def write_refusals(path=None, log=None):
    return (log or REFUSALS).flush(path)


def read_refusals(path=None):
    """The record at `path`, or an empty dict when there is none. Reads the same default the writer writes."""
    path = path or REFUSAL_FILE
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def not_a_placeholder(value, field=None, match_key=None, lane=None, log=None):
    """The value when it says something, `None` when it is a word for having nothing.

    A refused value is recorded with its reason before the `None` goes back, so the file says what was refused and
    why. `field` and `match_key` say where it was going, `lane` says which lane supplied it, and `log` says which
    writer records it. A call without a `field` is a probe for whether a value is a placeholder, not a refusal of a
    value, and it is not written.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value:
        return None
    if PLACEHOLDER.match(value):
        if field:
            (log or REFUSALS).record(value, field, match_key, lane)
        return None
    return value


_OFFSET_WITHOUT_COLON = re.compile(r'([+-]\d{2})(\d{2})$')


def is_a_time(value):
    """True when the value is a moment, `False` when it is a sentence, a word, or nothing.

    A field named for a moment promises one, and two rows carried a sentence in `read_at_utc` instead
    («منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية معلنة»). A non-empty string is truthy, so every
    condition written as `if row.get('read_at_utc')` read the sentence as the time the page was read, and the
    join that should have replaced it skipped the row because the field looked full.

    ISO 8601 accepts an offset written `+0200` as well as `+02:00`, so both are a time here; Python 3.10's
    `fromisoformat` refuses the first, and a check that refused it would report 27 good values as defects.
    `2026-12-05 10:30 Cairo` is not a time: a zone name is not an offset.
    """
    if not isinstance(value, str):
        return False
    s = value.strip()
    if not s:
        return False
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    m = _OFFSET_WITHOUT_COLON.search(s)
    if m and ':' not in s[-6:]:
        s = s[:m.start()] + m.group(1) + ':' + m.group(2)
    try:
        datetime.fromisoformat(s)
        return True
    except ValueError:
        return False
