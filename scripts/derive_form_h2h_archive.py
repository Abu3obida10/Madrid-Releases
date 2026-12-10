"""Form (last 5) and head-to-head for the followed fixtures, read out of our own team archive.

Every number here comes from a finished match in team_archive.json - a game 365scores itself returned with a
final score. Nothing is filled from memory and nothing is padded:
  * a team with 3 finished matches in the archive reports form_count = 3;
  * a team we could not resolve reports no form at all, with form_state "team_not_resolved" and the reason;
  * a fixture with no shared history reports h2h_count = 0, which is a real answer, not a gap.

Usage: derive_form_h2h_archive.py --center /tmp/c11.json --archive /downloads/out/team_archive.json \
       [--out /downloads/out/form_h2h.json] [--hours 48]
"""
import argparse, collections, datetime as dt, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ENDED = ('انتهت', 'انتهت بعد الوقت الإضافي', 'انتهت بركلات الترجيح', 'انتهت بعد وقت إضافي')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--center', required=True)
    ap.add_argument('--archive', default=os.path.join(ROOT, 'pipeline', 'team_archive.json'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'pipeline', 'form_h2h.json'))
    ap.add_argument('--hours', type=float, default=48)
    ap.add_argument('--form-size', type=int, default=5)
    a = ap.parse_args()
    c = json.load(open(a.center, encoding='utf8'))
    arch = json.load(open(a.archive, encoding='utf8'))
    teams, unresolved = arch['teams'], arch.get('unresolved') or {}
    now = dt.datetime.now(dt.timezone.utc)

    def kick(m):
        return dt.datetime.fromisoformat(m['kickoff_utc'].replace('Z', '+00:00'))

    def finished(rows):
        out = []
        for r in rows:
            if r.get('status') and r['status'] not in ENDED:
                continue
            st = r.get('kickoff_local') or ''
            try:
                when = dt.datetime.fromisoformat(st)
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            if when > now:
                continue
            out.append(r)
        out.sort(key=lambda r: r.get('kickoff_local') or '', reverse=True)
        return out

    fixtures = []
    for m in c.get('matches') or []:
        if not m.get('followed') or not m.get('kickoff_utc'):
            continue
        if not (now <= kick(m) <= now + dt.timedelta(hours=a.hours)):
            continue
        fixtures.append(m)
    fixtures.sort(key=kick)

    def team_block(m, side):
        tid = str(m.get('%s_team_id' % side))
        other = str(m.get('%s_team_id' % ('away' if side == 'home' else 'home')))
        t = teams.get(tid)
        if not t:
            u = unresolved.get(tid) or {}
            return {'team_ar': m.get('%s_ar' % side), 'form_state': 'team_not_resolved',
                    'form_reason': u.get('reason') or 'not read yet', 'form': [], 'form_count': None}
        rows = finished(t.get('matches') or [])
        form = []
        for r in rows[:a.form_size]:
            was_home = str(r.get('home_id')) == str(t.get('id_365'))
            gf, ga = (r['home_score'], r['away_score']) if was_home else (r['away_score'], r['home_score'])
            form.append({'kickoff': (r.get('kickoff_local') or '')[:10],
                         'opponent_ar': r.get('away_ar') if was_home else r.get('home_ar'),
                         'was_home': was_home, 'goals_for': gf, 'goals_against': ga,
                         'result': 'W' if gf > ga else ('D' if gf == ga else 'L'),
                         'competition': r.get('competition'), 'competition_ar': r.get('competition'), 'game_id_365': r.get('game_id_365')})
        return {'team_ar': m.get('%s_ar' % side), 'team_id_365': t.get('id_365'),
                'name_365': t.get('name_365'), 'form_state': 'ok' if form else 'no_finished_match',
                'form': form, 'form_count': len(form),
                'form_tally': dict(collections.Counter(f['result'] for f in form))}

    def h2h_block(m):
        hid, aid = str(m.get('home_team_id')), str(m.get('away_team_id'))
        home, away = teams.get(hid), teams.get(aid)
        if not home or not away:
            return {'h2h_state': 'team_not_resolved', 'h2h_count': None, 'meetings': []}
        rows = []
        for t, own in ((home, home.get('id_365')), (away, away.get('id_365'))):
            for r in finished(t.get('matches') or []):
                ids = {str(r.get('home_id')), str(r.get('away_id'))}
                if ids == {str(home.get('id_365')), str(away.get('id_365'))}:
                    rows.append(r)
        uniq = {}
        for r in rows:
            uniq[r.get('game_id_365')] = r
        meetings = []
        for r in sorted(uniq.values(), key=lambda r: r.get('kickoff_local') or '', reverse=True):
            home_is_home = str(r.get('home_id')) == str(home.get('id_365'))
            home_goals = r['home_score'] if home_is_home else r['away_score']
            away_goals = r['away_score'] if home_is_home else r['home_score']
            meetings.append({'kickoff': (r.get('kickoff_local') or '')[:10],
                             'home_team_ar': r.get('home_ar'), 'away_team_ar': r.get('away_ar'),
                             'score': '%d-%d' % (r['home_score'], r['away_score']),
                             'competition': r.get('competition'),
                             'fixture_home_result': 'W' if home_goals > away_goals else (
                                 'D' if home_goals == away_goals else 'L'),
                             'game_id_365': r.get('game_id_365')})
        tally = dict(collections.Counter(x['fixture_home_result'] for x in meetings))
        return {'h2h_state': 'ok', 'h2h_count': len(meetings), 'h2h_tally': tally,
                'meetings': meetings[:a.form_size]}

    out = []
    for m in fixtures:
        hb, ab = team_block(m, 'home'), team_block(m, 'away')
        hh = h2h_block(m)
        out.append({'match_key': m['match_key'], 'kickoff_utc': m['kickoff_utc'],
                    'competition_ar': m.get('competition_ar'),
                    'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar'),
                    'home': hb, 'away': ab, 'h2h': hh,
                    'complete': bool(hb['form_count'] and ab['form_count'])})
    both = [x for x in out if x['complete']]
    doc = {'schema': 'form-h2h/2',
           'source': 'team_archive.json - 365scores per-team results, resolved competitor ids',
           'generated_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'archive_summary': arch.get('summary'),
           'note': 'form_count is the number of finished matches actually found (never padded to 5). '
                   'h2h_count is the number of meetings actually found (0 is a real answer). A team that could '
                   'not be resolved to a 365 id reports form_state team_not_resolved instead of a number.',
           'summary': {'fixtures': len(out), 'both_teams_have_form': len(both),
                       'fixtures_with_h2h': sum(1 for x in out if (x['h2h']['h2h_count'] or 0) > 0),
                       'fixtures_missing_a_team': sum(1 for x in out if x['h2h']['h2h_state'] != 'ok')},
           'fixtures': out}
    json.dump(doc, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps(doc['summary'], ensure_ascii=False))
    for x in out:
        print('%-42s %s/%s  h2h=%s' % ((x['home_ar'] + ' x ' + x['away_ar'])[:42],
                                       x['home']['form_count'], x['away']['form_count'],
                                       x['h2h']['h2h_count']))


if __name__ == '__main__':
    main()
