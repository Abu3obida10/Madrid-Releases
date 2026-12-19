#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""365 -> FotMob player crosswalk, under the rules the parent set on 2026-12-07.

A 365sourced lineup sheet carries 365 athlete ids; the player page this repo reads is keyed by
FotMob player id. Nothing in the repo joins the two, and guessing one id space into the other is
the error class this build keeps paying for (a Cairo clock against a Z, a slug against a platform
id, a key space against a file name). So the join is deliberately narrow:

  * exact string equality on the name, inside ONE club's team_block. No case folding, no
    stripping of initials, no diacritic removal, no similarity, no transliteration;
  * the match must be unique inside that squad. Two players with the same name is a failure with
    a reason, never "take the first one";
  * anything else is unmatched with a reason - never a zero, never a dropped row;
  * no club block, no join. The club itself must be identified first, and that is a separate
    crosswalk (365 team id -> FotMob team id) which this module refuses to guess.

`crosswalk` returns ({player_name: (fotmob_id, None)} | {player_name: (None, reason)}).
"""
import json
import os


def squad_name_map(block):
    """name_latin -> [player_id, ...] for one club block. Lists, so duplicates stay visible."""
    out = {}
    for p in (block or {}).get('players') or []:
        name = p.get('name_latin')
        pid = p.get('player_id')
        if not name or not pid:
            continue
        out.setdefault(name, []).append(pid)
    return out


def match_name(name, name_map):
    """(player_id, None) on a unique exact match, (None, reason) otherwise."""
    if not name:
        return None, 'no_name_on_sheet'
    hits = name_map.get(name) or []
    if not hits:
        return None, 'no_exact_name_in_squad'
    if len(hits) > 1:
        return None, 'duplicate_name_in_squad'
    return hits[0], None


def crosswalk(shard, block):
    """Join one lineup shard's players to one club block. Home and away are separate clubs."""
    out = {}
    name_map = squad_name_map(block)
    if not block:
        for side in ('home', 'away'):
            for grp in ('starters', 'bench'):
                for p in ((shard.get(side) or {}).get(grp) or []):
                    if p.get('name_latin'):
                        out[(side, p['name_latin'])] = (None, 'no_club_block')
        return out
    for side in ('home', 'away'):
        for grp in ('starters', 'bench'):
            for p in ((shard.get(side) or {}).get(grp) or []):
                name = p.get('name_latin')
                out[(side, name)] = match_name(name, name_map)
    return out


def load_block(root, fotmob_team_id):
    if not fotmob_team_id:
        return None
    p = os.path.join(root, 'team_blocks', '%s.json' % fotmob_team_id)
    if not os.path.exists(p):
        return None
    with open(p, encoding='utf-8') as f:
        return json.load(f)
