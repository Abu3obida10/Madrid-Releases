# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Take a source's marker out of the scorer's name and put it where it belongs: a field.

Owner 2026-12-15 (parent 18:49 Cairo): "any marker inside a name that comes from the source (`[P]` · `(P)` · `[OG]`
· `[Y]` · `[R]` · `[A]` ...) becomes a type field and the name comes out clean. And a marker nobody understands:
the name is cleaned and the marker is written to `unparsed_markers` with its reason."

Measured on the served `live_ticks.json`, generation 2026-12-15T19:19:48.572Z, match `2026-12-14|20:00|ys:8667|ys:8586`:
the 365 source printed the scorer as `أولي ماكبيرني. [P]` on a goal whose `goal_type` was `normal`. The card showed
the bracket, and the structured field beside it contradicted what the bracket said.

The patch adds one reader, `splitNameMarkers`, at the two places a name enters the merge - `normRow` for a source row
and the spine map for a 365 event - so no downstream caller can receive a marked name, and it makes `finish` publish
`penalty` / `own_goal` from what the markers said plus `unparsed_markers` for what it could not read.

    python3 scripts/apply_goal_marker_patch.py --payload worker/madrid-live.deployed

Idempotent: a payload that already carries `splitNameMarkers` is left byte for byte.
"""

from __future__ import annotations

import argparse

MARK = 'splitNameMarkers'

READER = r"""
/* 2026-12-15 (parent 18:49 Cairo): a marker inside a name is a TYPE, and the name that reaches a screen is clean.
   Measured on the served live_ticks.json 2026-12-15T19:19:48.572Z: 365 printed the scorer as "أولي ماكبيرني. [P]"
   on a goal whose goal_type was 'normal', so the card showed the bracket and the field beside it disagreed.
   Every name enters the merge through normRow or the spine map below, so reading the marker here means no caller
   can pass a marked name on. A marker this file does not understand is stripped from the name too, and written to
   `unparsed_markers` - the name stays clean and nothing is dropped in silence. */
const NAME_MARKERS = [
  { re: /\[\s*P\s*\]/gi, kind: 'penalty', goal_type: 'penalty' },
  { re: /\(\s*P\s*\)/gi, kind: 'penalty', goal_type: 'penalty' },
  { re: /\[\s*OG\s*\]/gi, kind: 'own_goal', goal_type: 'own_goal' },
  { re: /\(\s*OG\s*\)/gi, kind: 'own_goal', goal_type: 'own_goal' },
];
export function splitNameMarkers(raw) {
  let s = String(raw == null ? '' : raw);
  const markers = [];
  const unparsed = [];
  for (const m of NAME_MARKERS) {
    m.re.lastIndex = 0;
    if (m.re.test(s)) { markers.push(m.kind); m.re.lastIndex = 0; s = s.replace(m.re, ' '); }
  }
  // anything still in brackets is a marker this file cannot read: the name is cleaned and the text is kept
  s = s.replace(/[\[\(\{]\s*([^\]\)\}]{1,12})\s*[\]\)\}]/g, (all, inner) => {
    const t = String(inner == null ? '' : inner).trim();
    if (t) unparsed.push(t);
    return ' ';
  });
  s = s.replace(/[\[\]\(\)\{\}]/g, ' ').replace(/\s+/g, ' ').trim();
  s = s.replace(/[\s.,،;:\-–—]+$/, '').trim();
  return { name: s || null, markers, unparsed_markers: unparsed };
}

function typeClass(t) {"""

NORMROW_BEFORE = """    type: String(g.type || 'normal'),
    player: g.player || null,"""
NORMROW_AFTER = """    type: String(g.type || 'normal'),
    // a marked name never travels: the row carries the clean name and the marker beside it
    player: splitNameMarkers(g.player).name,
    name_markers: splitNameMarkers(g.player).markers,
    unparsed_markers: splitNameMarkers(g.player).unparsed_markers,"""

SPINE_BEFORE = """      player: e.player || e.player_name || e.alt_player_name || null,
    }))"""
SPINE_AFTER = """      player: splitNameMarkers(e.player || e.player_name || e.alt_player_name).name,
      name_markers: splitNameMarkers(e.player || e.player_name || e.alt_player_name).markers,
      unparsed_markers: splitNameMarkers(e.player || e.player_name || e.alt_player_name).unparsed_markers,
    }))"""

FINISH_BEFORE = """  const goalType = String(type || 'normal');
  return {"""
FINISH_AFTER = """  const goalType = String(type || 'normal');
  // what the markers said about this goal, gathered from every row that named it
  const markerKinds = new Set();
  const unparsedMarkers = [];
  if (spine) {
    for (const k of (spine.name_markers || [])) markerKinds.add(k);
    for (const u of (spine.unparsed_markers || [])) unparsedMarkers.push(u);
  }
  for (const r of taken) {
    for (const k of (r.name_markers || [])) markerKinds.add(k);
    for (const u of (r.unparsed_markers || [])) unparsedMarkers.push(u);
  }
  const markerGoalType = markerKinds.has('penalty') ? 'penalty' : (markerKinds.has('own_goal') ? 'own_goal' : null);
  return {"""

GOALTYPE_BEFORE = """    goal_type: goalType,
    counts_in_score: counts,"""
GOALTYPE_AFTER = """    // a marker may only name a goal that counts: a disallowed goal stays disallowed whatever the bracket said
    goal_type: (counts && markerGoalType) ? markerGoalType : goalType,
    penalty: counts && markerKinds.has('penalty'),
    own_goal: counts && markerKinds.has('own_goal'),
    unparsed_markers: unparsedMarkers,
    counts_in_score: counts,"""


def apply(text: str) -> str:
    if MARK in text:
        return text
    for before in (NORMROW_BEFORE, SPINE_BEFORE, FINISH_BEFORE, GOALTYPE_BEFORE):
        if text.count(before) != 1:
            raise SystemExit('the payload does not carry exactly one of the anchors this patch needs: %r' % before[:60])
    text = text.replace('function typeClass(t) {', READER, 1)
    text = text.replace(NORMROW_BEFORE, NORMROW_AFTER, 1)
    text = text.replace(SPINE_BEFORE, SPINE_AFTER, 1)
    text = text.replace(FINISH_BEFORE, FINISH_AFTER, 1)
    text = text.replace(GOALTYPE_BEFORE, GOALTYPE_AFTER, 1)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read().decode('utf-8')
    out = apply(raw)
    if out.count('/*') != out.count('*/'):
        raise SystemExit('unbalanced comment markers after the patch: %d /* vs %d */' % (out.count('/*'), out.count('*/')))
    open(a.out or a.payload, 'wb').write(out.encode('utf-8'))


if __name__ == '__main__':
    main()
