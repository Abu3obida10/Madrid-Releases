#!/usr/bin/env python3
"""One spelling per channel key in match_channels.json: the same channel written two ways is one channel.

Pipeline parent 2026-12-11: channels_frequencies.json now publishes one key and one display name per channel,
but match_channels.json - the file the app reads for who shows a match - still carries the same channel under
two spellings. Measured on the served file at 2026-12-11 00:10Z: 61 distinct channel strings, 2 keys carrying
two spellings, one of them a casing difference alone («BEIN SPORTS XTRA 1» vs «beIN SPORTS XTRA 1») and one a
punctuation difference («MBC شاهد | رياضة» vs «MBC شاهد رياضة»). A consumer that keys a channel by the string it
reads therefore sees one channel as two.

The rule, applied to every channel string in the file (no channel is named here by hand):

  * the key is `channel_name_key.key`, the same fold the registry uses, so the two files agree;
  * per key, the spelling kept is the one the most pairs use; a tie goes to the spelling that appears first in
    the file, so the choice is the same on every run and needs no list;
  * every other spelling is rewritten to it, on `pairs[].channel`, `pairs[].channel_aliases` and the row's own
    `channel` - and the count of rewritten values is returned, so a lane that changes what the app shows says so.

The registry's Arabic display names are NOT copied in here: this fixes one channel being written two ways, it
does not translate a channel's name. That is a separate decision with a separate owner.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_name_key as nk  # noqa: E402


def _spellings(rows):
    """key -> {spelling: [count, first_position]}, counting every place a channel string is published."""
    seen, pos = {}, 0
    for r in rows:
        values = [r.get('channel')]
        for p in r.get('pairs') or []:
            if isinstance(p, dict):
                values.append(p.get('channel'))
        for v in values:
            if not isinstance(v, str) or not v.strip():
                continue
            k = nk.key(v)
            pos += 1
            slot = seen.setdefault(k, {}).setdefault(v, [0, pos])
            slot[0] += 1
    return seen


def winners(rows):
    """key -> the one spelling kept for it. Frequency first, then first appearance: no hand list."""
    out = {}
    for k, spellings in _spellings(rows).items():
        best = sorted(spellings.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[0][0]
        out[k] = best
    return out


def one_spelling(rows):
    """Rewrite every channel string to its key's kept spelling. Returns the counts the lane reports."""
    keep = winners(rows)
    stats = {'channel_keys': len(keep), 'keys_with_more_than_one_spelling': 0,
             'pairs_rewritten': 0, 'rows_rewritten': 0, 'aliases_rewritten': 0}
    for k, spellings in _spellings(rows).items():
        if len(spellings) > 1:
            stats['keys_with_more_than_one_spelling'] += 1
    for r in rows:
        touched = False
        if isinstance(r.get('channel'), str) and r['channel'].strip():
            want = keep.get(nk.key(r['channel']))
            if want and want != r['channel']:
                r['channel'] = want
                touched = True
        for p in r.get('pairs') or []:
            if not isinstance(p, dict):
                continue
            if isinstance(p.get('channel'), str) and p['channel'].strip():
                want = keep.get(nk.key(p['channel']))
                if want and want != p['channel']:
                    p['channel'] = want
                    stats['pairs_rewritten'] += 1
                    touched = True
            al = p.get('channel_aliases')
            if isinstance(al, list):
                for i, a in enumerate(al):
                    if isinstance(a, str) and a.strip():
                        want = keep.get(nk.key(a))
                        if want and want != a:
                            al[i] = want
                            stats['aliases_rewritten'] += 1
                            touched = True
        if touched:
            stats['rows_rewritten'] += 1
    stats['keys_with_more_than_one_spelling_after'] = sum(
        1 for spellings in _spellings(rows).values() if len(spellings) > 1)
    return stats


if __name__ == '__main__':
    import json
    path = sys.argv[1] if len(sys.argv) > 1 else 'match_channels.json'
    doc = json.load(open(path, encoding='utf-8'))
    rows = doc.get('matches') or []
    s = one_spelling(rows)
    print(json.dumps(s, ensure_ascii=False))
