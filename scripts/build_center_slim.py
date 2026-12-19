#!/usr/bin/env python3
"""A centre file with only what the worker's key bridges read: `match_key` and `legacy_keys`.

Owner 2026-12-14 (parent 09:48 Cairo). `match_center.json` passed the worker's own parse limit - 9,061,986 bytes
against `MC_MAX_BYTES = 8*1024*1024` at worker.js:2722 - so every route that needs the centre overlay is served with
`centre_skipped` and without it. The limit is ours, not the platform's, and the comment beside it records why it is
there: on 2026-12-13 a 8.2 MB file parsed in the isolate took /debug and /live_ticks.json to 1101.

The worker does not need the centre's matches. Measured on this bundle: the parsed centre is read for exactly two
things - `generated_utc`, and `matches[].legacy_keys`, which build the legacy half of the key bridge
(`__keyBridges`). So the slim file carries those two things and nothing else.

Measured 2026-12-14 on the repo's copy: 9,429,910 bytes / 67.5 ms to parse, against 76,830 bytes / 0.32 ms - 123x
smaller and 213x faster, with the same 859 matches.

Usage:
  build_center_slim.py            report the size it would write
  build_center_slim.py --write    write match_center.slim.json
"""
import argparse
import json
import os

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'match_center.json')
OUT = os.path.join(ROOT, 'match_center.slim.json')
NOTE = ('slim centre: what the worker reads from the centre and what the app reads off the route it serves - '
        'match_key, legacy_keys, kickoff_utc, status, minute, home_ar, away_ar, home_team_id, away_team_id, '
        'score_home, score_away, score, status_as_of, updated_at, score_verified, score_note_ar, scorers, '
        'competition_ar, channel_ar, channel_alt, channel_others, channel_state, channel_app, commentator_ar, '
        'stadium_ar, referee_ar, round_ar, goals_state, '
        'team_name_provenance - plus the stamp. Built by scripts/build_center_slim.py; match_center.json stays the '
        'file every other lane reads. `last_read_at` is the centre\'s own read stamp, copied as it stands and never '
        'written when the centre carries none.')

# 2026-12-17 (parent 11:15 Cairo): 471 of the 880 served rows draw "مش معروف" beside a channel that is simply not
# announced yet. The card's channelLine() reads `state` off the row, and this projection dropped `channel_state`, so
# every reason - the source is silent, nobody read it, the source named nobody - collapsed into one word on the screen.
# `channel_app` went with it for the same reason. Both are copied exactly as the full row states them.
#
# The list below is the rule that stops this happening a fifth time. Each of the four previous versions of this file
# added one more field that the card reads and the projection dropped, and each was found by looking at the screen.
# A field the card reads is now written down here once; the build refuses to write a row that does not carry every
# one of them, so a new field on the full row reaches this list or the build goes red - it does not go missing quietly.
CARD_FIELDS = (
    'match_key', 'legacy_keys', 'status', 'kickoff_utc', 'score', 'status_as_of', 'updated_at',
    'score_verified', 'score_note_ar', 'home_ar', 'away_ar', 'team_name_provenance', 'minute',
    'home_team_id', 'away_team_id', 'score_home', 'score_away', 'scorers', 'competition_ar',
    'channel_ar', 'channel_alt', 'channel_others', 'channel_state', 'channel_app', 'commentator_ar',
    'stadium_ar', 'referee_ar', 'round_ar', 'round_source', 'goals_state',
    # 2026-12-19 (parent 19:41 EET): `goals_state` reached the card and said "the list is short" while `goals_missing`
    # and `goals_withheld` were dropped here, so the screen could not say short BY HOW MANY. A state without its
    # number is half a sentence. `score_used` and `score_fields_disagree` are named too: a field a report promises is
    # either on the row or not promised at all.
    'goals_missing', 'goals_withheld', 'score_fields_disagree',
)
# 2026-12-14 (parent 10:57 Cairo): the first version of this file carried match_key and legacy_keys only, because
# __keyBridges reads only those. But mcBase() returns the same parsed document and derivedCentre() builds
# /match_center.json from it - status, kickoff_utc and score are what that route overlays ticks onto. Measured on the
# served route that morning: 859 rows carrying `match_key` and `legacy_keys` and nothing else, so the document the app
# falls back to had no score at all. These are the fields the derived centre reads, and nothing more.


# Owner 2026-12-19 (parent 20:18 EET): the fields this projection leaves out, and why, written here so a reader does
# not have to infer it from their absence - a field dropped in silence looks like a field that never existed.
#
#   score_used              - published by the centre as null on all 926 rows: the value lives in match_live.json and
#                             the centre never computes it. A field the document does not fill is a field that lies,
#                             so it is out of this file; a screen that needs it reads match_live.json.
#   goals_partial           - 121 rows on the full centre; the card reads goals_state and goals_missing instead.
#   goals_not_goals_removed - 129 rows; a count of entries the builder took out, not something a card shows.
#   goals_mismatch          - 94 rows; the guard's own record of a list that does not add up, carried by goals_state
#                             + goals_missing on this file.
#   goals_cancelled_without_a_goal - 48 rows; the same record, for a cancelled goal.
#   goals_removed_since_previous   - 5 rows; a difference between two builds, which this file does not carry.
#   goals_filled_from_pages        - 3 rows; provenance of an added goal, kept on the full centre.
# Add any of them back to CARD_FIELDS and to _row() the moment a card reads it: the list is the rule.


def _score_fields_disagree(m):
    """Whether the row's two ways of stating the score disagree, or None when one of them is not stated."""
    sc = m.get('score') or {}
    home, away = sc.get('home'), sc.get('away')
    sh, sa = m.get('score_home'), m.get('score_away')
    if home is None or away is None or sh is None or sa is None:
        return None
    return [home, away] != [sh, sa]


def _row(m):
    """The fields derivedCentre() reads off a centre row, and no others."""
    sc = m.get('score') or {}
    # 2026-12-17 (parent 12:28 Cairo): this said `return {`, so the dict was returned on the spot and the
    # `assert_card_fields(row)` and `return row` below it were unreachable - the guard I added at 11:15 never ran,
    # and the centre lane failed its unit tests on `build_center_slim.py:118: statement after a Return` from that
    # commit onward, which is why match_center.json stood at 09:31:15Z while three runs reported green.
    row = {
        'match_key': m.get('match_key'),
        'legacy_keys': m.get('legacy_keys') or [],
        'status': m.get('status'),
        'kickoff_utc': m.get('kickoff_utc'),
        'score': ({'home': sc.get('home'), 'away': sc.get('away'), 'as_of': sc.get('as_of')} if sc else None),
        'status_as_of': m.get('status_as_of'),
        'updated_at': m.get('updated_at'),
        # 2026-12-14 (parent 16:33 Cairo): the guard writes score_verified and score_note_ar on the full row and the
        # app reads this file, so the marker never reached the screen. Both keys are on EVERY row here: a row with
        # no key and a row whose value is false are two different facts and a reader has to be able to tell them
        # apart. score_verified is null where the row has no score at all; score_note_ar is copied only where the
        # full row carries it, so 'النتيجة مش مؤكدة' never appears on a confirmed row.
        'score_verified': m.get('score_verified'),
        'score_note_ar': m.get('score_note_ar'),
        # 2026-12-16 (parent 09:52 Cairo): the app reads its match list from THIS route and parses `home_ar` /
        # `away_ar` off every row (LiveMatch.rowToInfo), and the slim row carried neither - measured on the served
        # file: 872 rows, 0 with a team name. The names the app showed came from its own baked snapshot, so a name
        # fixed in the centre never reached the screen. The two names and the record of which file states each one
        # are copied as they stand; nothing here decides a name.
        'home_ar': m.get('home_ar'),
        'away_ar': m.get('away_ar'),
        'team_name_provenance': m.get('team_name_provenance'),
        # 2026-12-16 (parent 10:37 Cairo): the app parses 21 fields off every row of the route this file feeds, and
        # the row carried 12. The rest - the scorer list, the channel, the commentator, the stadium, the referee, the
        # round, the competition and the two team ids - were dropped here, so the cards lost them the moment the
        # tick's centre read was newer than the published file. Each one is copied exactly as the full row states it,
        # including where it is null: a field this file omits and a field the centre states as null are two different
        # facts, and the second is the centre saying it has none. `minute` is copied for the same reason; measured on
        # the centre today it is null on every row, so it is not a value this build invents.
        'minute': m.get('minute'),
        'home_team_id': m.get('home_team_id'),
        'away_team_id': m.get('away_team_id'),
        'score_home': m.get('score_home'),
        'score_away': m.get('score_away'),
        'scorers': m.get('scorers'),
        'competition_ar': m.get('competition_ar'),
        'channel_ar': m.get('channel_ar'),
        'channel_alt': m.get('channel_alt'),
        'channel_others': m.get('channel_others'),
        'commentator_ar': m.get('commentator_ar'),
        'stadium_ar': m.get('stadium_ar'),
        'referee_ar': m.get('referee_ar'),
        'round_ar': m.get('round_ar'),
        # 2026-12-18 (parent 16:42 Cairo): the card field list carries the round; without the word for where it
        # came from, an empty round on this file cannot be told from a round that was dropped.
        'round_source': m.get('round_source'),
        # 2026-12-16 (parent 11:03 Cairo): three finished rows shipped with a score above zero and no goal list, and
        # the slim row carried no field that says why - `goals_state` was on the full row and the projection dropped
        # it, so an empty list and a list nobody read looked the same on the screen. Copied as the centre states it;
        # measured on the centre today: recorded 264, not_recorded 98, incomplete 36, zero_zero 24.
        'goals_state': m.get('goals_state'),
        # The count behind the state, and what was held back - null when the centre states nothing, which is a
        # different fact from the projection dropping the key.
        'goals_missing': m.get('goals_missing'),
        'goals_withheld': m.get('goals_withheld'),
        'score_fields_disagree': _score_fields_disagree(m),
        # 2026-12-17 (parent 11:15 Cairo): see CARD_FIELDS. `channel_state` is the row's own word for why there is a
        # channel or not; without it the card cannot tell 'المصدر ساكت' from 'إحنا ماقريناش'. `channel_app` is the
        # app-side channel the registry states; measured on the centre today it is null on all 880 rows, and a field
        # the centre states as null is a different fact from a field this file omits.
        'channel_state': m.get('channel_state'),
        'channel_app': m.get('channel_app'),
    }
    assert_card_fields(row)
    return row


def assert_card_fields(row):
    """Stop the build when the row this file writes is missing a field the card reads.

    Its own function so a test can hand it a row with one field removed and watch it refuse: the failure this guards
    against is silent, so the guard against it has to be demonstrable.
    """
    missing = [f for f in CARD_FIELDS if f not in row]
    if missing:
        raise SystemExit('build_center_slim: the projection drops %s, which the card reads - add it to _row() or '
                         'take it out of CARD_FIELDS' % ', '.join(missing))


def slim(doc):
    out = {
        'schema': doc.get('schema'),
        'generated_utc': doc.get('generated_utc'),
        'note': NOTE,
        'updated_at': doc.get('updated_at'),
        'matches': [_row(m) for m in (doc.get('matches') or []) if m.get('match_key')],
    }
    # 2026-12-14 (parent 13:31 Cairo): the worker serves /match_center.json out of THIS file, so the read stamp the
    # centre build writes (`last_read_at`, the newest source read the rows stand on) never reached the served
    # document - guard_read_at read the route and reported match_center.json with no read stamp while the full file
    # on main carried one. The stamp is copied, never made: it is the centre's own `last_read_at` and nothing else.
    # A source with no read stamp writes no stamp here, so the route cannot claim a read the build did not do.
    if doc.get('last_read_at'):
        out['last_read_at'] = doc['last_read_at']
    return out


def check_the_written_file(path):
    """Read the file this build just wrote and refuse if any field the card reads is missing from a row.

    Owner 2026-12-19 (parent 20:03 EET): the check belongs on the output, not on a row built in a test. Measured that
    evening on the served file: goals_state on 926 rows and goals_missing / goals_withheld / score_used /
    score_fields_disagree on 0 - the builder had them, the file did not, and the tests were green.
    """
    written = json.load(open(path, encoding='utf-8')).get('matches') or []
    missing = {}
    for field in CARD_FIELDS:
        absent = sum(1 for r in written if field not in r)
        if absent:
            missing[field] = absent
    print('slim output checked: %d row(s); fields the card reads that the written file does not carry: %s'
          % (len(written), ', '.join('%s on %d' % kv for kv in sorted(missing.items())) or 'none'))
    if missing:
        raise SystemExit('build_center_slim: the file just written drops %s - the row builder and the writer '
                         'disagree, and the published file is the one that matters' % ', '.join(sorted(missing)))
    return len(written)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args()
    doc = json.load(open(SRC, encoding='utf-8'))
    out = slim(doc)
    # Owner 2026-12-19 (parent 21:56 EET): "الحارس اللي نزل النهاردة هو اللي موقّف المركز." The guard that refuses a
    # published file with no author landed before this writer named one, and this file is one of the three it named:
    # match_center.slim.json, match_goals.json, sources.json. The guard is right; the order was wrong. Written here,
    # from the commit the build started from, in the same shape save_feed writes.
    try:
        import feed_stamp as _fs
        _sha, _state = _fs.code_sha_and_state(os.path.dirname(os.path.abspath(__file__)))
        if _sha:
            out['built_from_sha'] = _sha
            out['built_from_sha_state'] = _state
    except Exception:  # noqa: BLE001 - a tree without git says nothing rather than failing the write
        pass
    body = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    print('centre %d bytes / %d matches -> slim %d bytes / %d matches (%.1f%% of the original)'
          % (os.path.getsize(SRC), len(doc.get('matches') or []), len(body.encode('utf-8')),
             len(out['matches']), 100.0 * len(body.encode('utf-8')) / os.path.getsize(SRC)))
    if args.write:
        with open(OUT, 'w', encoding='utf-8') as f:
            f.write(body)
        print('wrote %s' % OUT)
        # Owner 2026-12-19 (parent 20:03 EET): "قيس الأربعة على المخرج نفسه بعد البناء، قبل الدفع - عشان المرة الجاية
        # الرقم يبقى من الملف مش من النية." Measured that evening on the served file: goals_state on 926 rows and
        # goals_missing / goals_withheld / score_used / score_fields_disagree on 0 - the builder had them and the file
        # did not, and nobody could see it because the check ran in a test against a row, not against the output.
        check_the_written_file(OUT)


if __name__ == '__main__':
    main()
