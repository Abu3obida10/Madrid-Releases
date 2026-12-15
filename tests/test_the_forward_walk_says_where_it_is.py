"""The forward walk says where it is once a minute, and names the row it last refused.

Owner 2026-12-15 (parent 15:35 Cairo). Run 49545936931 sat inside the `Channels` step from 13:01:10Z to 13:21:38Z
and printed one line in that whole time, so nothing in the log separated "reading 21 pages at 62 s each" from
"hung". The step was in fact working. These tests pin the two things that make the difference readable: a line
every minute with how far the walk got, and the last refusal carried in it.
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import forward_walk as fw  # noqa: E402


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


def _progress(total, clock, out, every=60.0):
    return fw.Progress(total=total, every=every, clock=clock, out=out)


def test_under_a_minute_it_is_quiet():
    """Silence for the first minute is right: a line per row would be noise, and noise is not visibility."""
    clock, out = Clock(), io.StringIO()
    prog = _progress(3, clock, out)
    prog.tick()
    prog.tick()
    assert out.getvalue() == ''


def test_a_minute_in_it_says_how_far_it_got():
    clock, out = Clock(), io.StringIO()
    prog = _progress(21, clock, out)
    prog.tick()
    prog.tick()
    prog.tick()
    clock.t = 61.0
    prog.tick()
    line = out.getvalue().strip()
    assert line.startswith('walking: 4 of 21'), line
    assert '61s elapsed' in line, line
    assert 'refused 0' in line, line
    assert 'last refused: none' in line, line


def test_the_line_names_the_last_refusal():
    """A run refusing every row has to say so while it runs, not only in the closing summary."""
    clock, out = Clock(), io.StringIO()
    prog = _progress(2, clock, out, every=0.0)
    prog.tick('no match row on the site names both clubs')
    line = out.getvalue().strip()
    assert 'walking: 1 of 2' in line, line
    assert 'refused 1' in line, line
    assert 'last refused: no match row on the site names both clubs' in line, line


def test_the_walk_reports_every_candidate_it_resolves(monkeypatch):
    """The counter counts the walk's own loop: one tick per candidate, refusal or not."""
    clock, out = Clock(), io.StringIO()
    seen = []

    def fake_resolve(site, cand):
        seen.append(cand.home_ar)
        if cand.home_ar == 'أوروبا':
            return None, 'no match row on the site names both clubs'
        return {'match_key': 'k'}, None

    monkeypatch.setattr(fw, 'resolve_fixture', fake_resolve)
    cands = [fw.Candidate(date='2026-12-15', home_ar='أوروبا', away_ar='مالقا', competition_ar='كأس'),
             fw.Candidate(date='2026-12-15', home_ar='زامورا', away_ar='بيتيس', competition_ar='كأس')]
    prog = _progress(2, clock, out, every=0.0)
    rows_out, appended, refused = fw.walk(None, cands, [], progress=prog)

    text = out.getvalue()
    assert 'walking: 1 of 2' in text, text
    assert 'walking: 2 of 2' in text, text
    assert 'last refused: no match row on the site names both clubs' in text, text
    assert 'walk finished: 2 of 2' in text, text
    assert 'refused 1' in text, text
    assert seen == ['أوروبا', 'زامورا']
    assert len(refused) == 1


def test_the_walk_prints_a_closing_line_even_with_nothing_to_do():
    """A walk of zero candidates still says it ran: an empty step and a step that never started look the same."""
    clock, out = Clock(), io.StringIO()
    prog = _progress(0, clock, out)
    fw.walk(None, [], [], progress=prog)
    assert 'walk finished: 0 of 0' in out.getvalue()
