"""Club name aliases: one canonical name per club, the variants kept as aliases.

Owner 2026-12-07. This table decides only which string a card prints. It never merges two
team ids, and it is not a source of identity: a club is its id.

The three rules that make it safe, and why each one exists:

1. The canonical name is the spelling competition_standings publishes. It is the fuller,
   official form; the feed spelling becomes the alias.
2. An age-group name is never an alias of a senior club. فرنسا and فرنسا تحت 17 are two
   different teams. Aliasing them would put a senior badge on a U17 fixture, which is the
   kind of error nobody sees until a user does.
3. A short name that is also a club of its own somewhere else is never aliased globally.
   الأهلي (Egypt) and الأهلي طرابلس (Libya) share a prefix and are different clubs. When
   the short name is genuinely the same club, the alias carries `scope`: the competitions
   where the pair was evidenced. الهلال is the live example - الهلال in the African
   Champions League is الهلال السوداني, but الهلال in the Saudi league is another club.
"""
import re
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

AGE_GROUP_MARKERS = ('تحت', 'U17', 'U19', 'U20', 'U21', 'U23')

# Two clubs that share a prefix and are never one club. A scoped alias does not help here:
# الأهلي (Egypt) and الأهلي طرابلس (Libya) are different teams wherever they play.
_FORBIDDEN = (
    ('الأهلي', 'الأهلي طرابلس'),
)


def norm(name):
    return ar .fold (name ,form =None ,lower =False ,keep ='all')


def is_age_group(name):
    n = (name or '')
    return any(m in n for m in AGE_GROUP_MARKERS)


def validate(doc, feed_names=(), standings_names=()):
    """Return a list of problems. Empty means the table is safe to apply.

    feed_names / standings_names are optional: when given, a prefix alias that is also a
    standalone club in another competition must carry `scope`.
    """
    problems = []
    if not isinstance(doc, dict):
        return ['document is not a dict']
    blocked = {(norm(a), norm(b)) for a, b in _FORBIDDEN}
    # Owner 2026-12-10: a pair whose short name is another club somewhere else is never a global alias. The
    # refusal has to live here, where every writer passes, not in a comment: a global alias merges two clubs on
    # one page and nobody notices until a user does.
    scoped_only = {(norm(p.get('a')), norm(p.get('b'))): p.get('why')
                   for p in (doc.get('scoped_only_pairs') or []) if isinstance(p, dict) and p.get('a') and p.get('b')}
    for item in (doc.get('do_not_alias') or []):
        if isinstance(item, dict):
            blocked.add((norm(item.get('a')), norm(item.get('b'))))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            blocked.add((norm(item[0]), norm(item[1])))
    for entry in doc.get('clubs') or []:
        can = entry.get('canonical')
        als = entry.get('aliases') or []
        if not can:
            problems.append('entry without a canonical name: %r' % (entry,))
            continue
        if not als:
            problems.append('entry with no aliases: %r' % (can,))
        for al in als:
            if norm(al) == norm(can):
                problems.append('alias equal to canonical: %r' % (can,))
            if is_age_group(al) != is_age_group(can):
                problems.append('age-group mixed with a senior name: %r -> %r' % (al, can))
            if (norm(al), norm(can)) in blocked or (norm(can), norm(al)) in blocked:
                problems.append('blocked merge: %r -> %r' % (al, can))
            key = (norm(al), norm(can)) if (norm(al), norm(can)) in scoped_only else (norm(can), norm(al))
            if key in scoped_only and not entry.get('scope'):
                problems.append('scoped-only pair added as a global alias: %r -> %r (refused: %s)'
                                % (al, can, scoped_only[key] or 'the name is another club elsewhere'))
            if norm(al) and norm(can).startswith(norm(al) + ' '):
                if not entry.get('scope') and not entry.get('global_ok_why'):
                    problems.append('prefix alias without scope: %r -> %r' % (al, can))
                elif feed_names or standings_names:
                    other = {c for c in entry['scope']}
                    if not other:
                        problems.append('prefix alias with empty scope: %r -> %r' % (al, can))
    return problems


def canonical_of(name, doc, competition=None):
    """The canonical name for a club string, or the string itself when it is unknown.

    A scoped alias applies only inside its scope: pass the competition the card belongs to.
    Without a competition a scoped alias is not applied, because the point of the scope is
    that the same short name means another club somewhere else.
    """
    n = norm(name)
    for entry in doc.get('clubs') or []:
        if norm(entry.get('canonical')) == n:
            return entry['canonical']
        for al in entry.get('aliases') or []:
            if norm(al) != n:
                continue
            scope = entry.get('scope')
            if scope and (competition or '').strip() not in scope:
                continue
            return entry['canonical']
    return name
