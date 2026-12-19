# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""A score taken from a pinned live read must be able to name the match it was read from.

Owner 2026-12-12 (parent): the details frame showed Trabzonspor 0-1 and he said the match ended 2-0. The live lane
had read 365scores game 4828867 (Saportalo v Red Star) for our fixture 2026-12-10|17:45|ys:9752|ys:7758
(Trabzonspor v Yablonec) - same competition, same kickoff minute - and wrote that game's result onto our row. The
pin that chose it matched on a kickoff tolerance and a similarity between Arabic names, so the two fixtures were
indistinguishable to it. A wrong number on a live card costs more than a missing one: it is a result the reader has
no way to doubt.

Two rules, and they are separate on purpose:

  * identity is an ID, not a name. A pinned read is accepted only when BOTH sides carry a team id and those ids are
    the fixture's own. No id on either side is a refusal, not a weaker match - the name is supporting evidence, it
    is never the reason a score is accepted.
  * a refusal is written down. The row keeps no score from that read and says why, with the game id it refused, so
    the next reader sees a decision rather than a gap.

Measured on the published lane on 2026-12-12 (311 ticks, 310 carrying a 365 read): one 365 id served two fixtures
(4789405, a moved kickoff - not a wrong read) and one tick's seen_by carried two different ids (4903871 x6 then
4828406), which is the shape that produced the Trabzonspor row. The id half of the rule is enforceable today with
the data the lane already carries. The team-id half needs the pinned game's two competitor ids, which the lane does
not receive yet - `team_evidence` is the rule, ready for the day the tick carries them.
"""

# One fixture is one game at the source. A tick that was fed by two different games is a pin that changed its mind
# while the match was being played, and neither number can be trusted for the row.
MAX_GAME_IDS = 1

# Only a score that came from a pinned 365scores read is judged here. The lane writes other sources under the same
# `live-lane/` prefix - `live-lane/schedule_window_guard` is the lane's own inference from the clock, with no game
# behind it at all - and judging those against a pin rule refuses a number the rule was never about. Measured on the
# published lane 2026-12-12: one such row (2026-12-08|20:00|ys:10260|ys:178475) was refused by a rule that only
# meant to look at pins.
PIN_SOURCES = ('live-lane/365scores', 'live-lane/365_score', '365_score')


def game_ids(tick):
    """The 365scores game ids this tick was read from, in first-seen order, without repeats."""
    out = []
    for seen in (tick or {}).get('seen_by') or []:
        src = str((seen or {}).get('source') or '')
        if not src.startswith('365:'):
            continue
        gid = src.split(':', 1)[1].strip()
        if gid and gid not in out:
            out.append(gid)
    return out


def id_evidence(tick, claimed_elsewhere=()):
    """(ok, why) for the id half of the rule.

    `claimed_elsewhere` is the other match_keys in the same lane that were read from the same game id. One game is
    one fixture, so an id claimed by a second fixture means at least one of the two rows carries another match's
    number and neither can be published as fact.
    """
    ids = game_ids(tick)
    if not ids:
        return False, 'no 365scores game id behind this read'
    if len(ids) > MAX_GAME_IDS:
        return False, 'the pin changed its mind: this tick was read from %d games (%s)' % (len(ids), ', '.join(ids))
    claimed = [k for k in (claimed_elsewhere or ()) if k]
    if claimed:
        return False, 'game %s is also claimed by %s, and one game is one fixture' % (ids[0], ', '.join(sorted(claimed)))
    return True, None


def team_evidence(our_home_id, our_away_id, game_home_id, game_away_id):
    """(ok, why) for the identity half of the rule.

    Both sides, both ids, or a refusal. A missing id is not a weaker match - it is the absence of the one fact that
    can tell two fixtures in the same competition at the same minute apart, which is exactly the pair the pin got
    wrong. Names are not consulted here on purpose: a name similarity is what accepted the wrong game.
    """
    if our_home_id is None or our_away_id is None:
        return False, 'the fixture carries no team id on %s side' % ('both' if our_home_id is None and our_away_id is None else 'one')
    if game_home_id is None or game_away_id is None:
        return False, 'the pinned game carries no competitor id on %s side' % ('both' if game_home_id is None and game_away_id is None else 'one')
    if (int(our_home_id), int(our_away_id)) != (int(game_home_id), int(game_away_id)):
        return False, ('the pinned game is not this fixture: ids %s-%s against %s-%s'
                       % (game_home_id, game_away_id, our_home_id, our_away_id))
    return True, None


def refuse(live, lane, team_ids_of=None):
    """Apply the rule to the rows the lane scored. Returns (refused, unverified, kept).

    The two halves are not the same act, and this is the difference between a guard and a tantrum:

      * the id half is evidence the lane already carries, so a row that fails it is REFUSED - the number goes, the
        reason is written, the fixture stays. Measured on the published lane on 2026-12-12: 2 of 310 reads fail it
        (one game id on two fixtures, one tick with two ids).
      * the identity half needs the pinned game's two competitor ids, which the worker does not publish yet. Absent
        is not the same as wrong: a row whose read cannot be identified is kept and MARKED `pin_unverified` with the
        game id, and counted, so the gap is visible and the number is not silently trusted either. On the day the
        worker publishes the ids, a row that carries them and does not match is refused like the id half.
    """
    ticks = (lane or {}).get('matches') or {}
    rows = live.get('rows') or []
    by_id = {}
    for key, tick in ticks.items():
        for gid in game_ids(tick):
            by_id.setdefault(gid, []).append(key)
    refused, unverified, kept = [], [], 0
    for row in rows:
        block = row.get('score') if isinstance(row.get('score'), dict) else {}
        if str(block.get('source') or '') not in PIN_SOURCES:
            continue
        key = row.get('match_key')
        tick = ticks.get(key) or {}
        ok, why = id_evidence(tick, [k for gid in game_ids(tick) for k in by_id.get(gid, []) if k != key])
        if ok:
            seen = [s for s in (tick.get('seen_by') or []) if str((s or {}).get('source') or '').startswith('365:')]
            seen = seen[0] if seen else {}
            ours = team_ids_of(key) if team_ids_of else (row.get('ys_home_team_id'), row.get('ys_away_team_id'))
            have_game_ids = seen.get('home_id') is not None and seen.get('away_id') is not None
            if have_game_ids:
                ok, why = team_evidence(ours[0], ours[1], seen.get('home_id'), seen.get('away_id'))
            else:
                row['pin_unverified'] = {'why': 'the pinned game publishes no competitor id, so this read cannot be '
                                                 'identified by team', 'game_ids': game_ids(tick)}
                unverified.append(key)
                kept += 1
                continue
        if ok:
            kept += 1
            continue
        block['home'] = None
        block['away'] = None
        block['cleared'] = 'pin refused: ' + why
        row['score_home'] = None
        row['score_away'] = None
        row['score_refused_pin'] = {'why': why, 'game_ids': game_ids(tick),
                                    'source': str(block.get('source') or '')}
        refused.append((key, why))
    return refused, unverified, kept
