#!/usr/bin/env python3
"""One rule, applied wherever a side is assembled: a side renders in one script.

A squad with four Arabic names and seven Latin ones reads as half-translated on the card.
If most of a side has no Arabic name, the whole side is shown in Latin instead - Latin is
allowed, and consistent Latin is honest in a way a mixed column is not. Nothing is ever
transliterated or invented to fill the gap.
"""
import re


def apply(fixture):
    """Set fixture[side]['name_script'] to 'ar' or 'latin' for each side that has starters."""
    for side in ('home', 'away'):
        s = fixture.get(side) or {}
        starters = s.get('starters') or []
        if not starters:
            continue
        with_ar = sum(1 for p in starters if (p.get('name_ar') or '').strip())
        # majority rule: a side is Arabic only if at least half of it has an Arabic name
        s['name_script'] = 'ar' if with_ar * 2 >= len(starters) else 'latin'
        s['name_ar_count'] = with_ar
    return fixture


def display_name(player, script):
    """The name to show for one player under the side's chosen script."""
    if script == 'latin':
        return player.get('name_latin') or player.get('name_ar')
    return player.get('name_ar') or player.get('name_latin')


BAND_AR = {'DF': 'الدفاع', 'MF': 'الوسط', 'FW': 'الهجوم'}
ROW_ORD_AR = ('الأول', 'الثاني', 'الثالث', 'الرابع', 'الخامس', 'السادس', 'السابع', 'الثامن')


def apply_rows(fixture):
    """Lay a side out in rows taken from its own formation string.

    Two things the sources do not guarantee, both found on real cards:

    - the goalkeeper is not always first in the array (82 of 97 sides today list him last),
      so he is found by his position code rather than by his index;
    - the outfielders are not always listed from defence to attack, so they are stably sorted
      by position code before the formation digits cut them into bands.

    The formation string is the authority for the shape: the bands come from it, labelled
    الدفاع for the first, الهجوم for the last, الوسط between. A player's own position code
    stays in the record but does not relabel its row. lineup_order records the display order,
    so a renderer never has to guess.
    """
    RANK = {'DF': 0, 'MF': 1, 'FW': 2}
    for side in ('home', 'away'):
        sd = fixture.get(side) or {}
        starters = sd.get('starters') or []
        sd.pop('rows', None)
        sd.pop('lineup_order', None)
        # Owner 2026-12-09 06:59: a player's row is the row he STANDS in, read from the source's own y - the same
        # coordinate the card draws from. The rule this replaces cut the formation's row counts out of players
        # grouped DF/MF/FW, so when the source's counts did not fill the shape it borrowed the next group's first
        # man and stamped him with the row's code (Real Madrid's Bellingham, a midfielder, labelled a defender;
        # Arsenal's Gyokeres, a forward, labelled a midfielder). Measured on the published export: 116 of 792
        # players in 54 sides. A row is geometry, not a classification: it is named a row, a player with no
        # coordinate gets no row at all, and no field claims a band the source never gave him.
        # Owner 2026-12-09 14:35 Cairo (parent): the row is no longer derived here from `y`. It comes from `line`,
        # which build_expected_lineups.attach_lines writes once, where the eleven is read, and guards there: a side
        # whose bands do not match its formation gets no line, and neither does a side whose coordinates we drew
        # ourselves. row_index is line + 1 and nothing else, and it is null whenever line is null.
        # Do not read `y` here again. A second computation in this file is a second source for one number, and the
        # two drift the moment either rule changes - which is exactly what happened before this.
        for p in starters:
            p.pop('row_position', None)
            p.pop('band_label_ar', None)
            line = p.get('line')
            if not isinstance(line, int) or isinstance(line, bool):
                p['row_index'] = None
                p['row_label_ar'] = None
                continue
            i = line + 1
            p['row_index'] = i
            p['row_label_ar'] = 'الصف ' + (ROW_ORD_AR[i - 1] if i <= len(ROW_ORD_AR) else str(i))

        if len(starters) != 11:
            continue
        codes = [p.get('position') for p in starters]
        gk = next((i for i, c in enumerate(codes) if c == 'GK'), None)
        notes = []
        if gk is None:
            gk = 0
            notes.append('no_gk_code')
        outfield = sorted((i for i in range(11) if i != gk), key=lambda i: RANK.get(codes[i], 1))
        order = [gk] + outfield
        # Owner 2026-12-08 (parent 17:18 Cairo, from the lineup screen): the array itself is now in display order -
        # goalkeeper, then defence, midfield, attack, the feed's own order kept inside each band. A screen that draws
        # the eleven in the order it receives them used to put a forward in goal (Joan Garcia last for Barcelona),
        # and `lineup_order` was the only record of the right order. lineup_order is now the identity, and every
        # index below (rows from/to) refers to this array.
        sd['starters'] = [starters[i] for i in order]
        starters = sd['starters']
        order = list(range(11))

        form = (sd.get('formation') or '').replace('\u2013', '-').replace('\u2014', '-')
        parts = [p.strip() for p in form.split('-')]
        if all(p.isdigit() for p in parts) and sum(int(p) for p in parts) == 10 and len(parts) >= 2:
            counts = [int(p) for p in parts]
            labels = ['DF'] + ['MF'] * (len(counts) - 2) + ['FW']
            rows_source = 'formation_string'
        else:
            runs = []
            for i in outfield:
                lab = {'DF': 'DF', 'MF': 'MF', 'FW': 'FW'}.get(codes[i], 'MF')
                if runs and runs[-1][0] == lab:
                    runs[-1][1] += 1
                else:
                    runs.append([lab, 1])
            counts = [c for _, c in runs]
            labels = [lab for lab, _ in runs]
            rows_source = 'position_codes'
        if sum(counts) != 10:
            counts, labels, rows_source = [10], ['MF'], 'position_codes'

        rows, idx = [{'position': 'GK', 'label_ar': 'حارس مرمى', 'count': 1, 'from': 0, 'to': 1}], 1
        for c, lab in zip(counts, labels):
            rows.append({'position': lab, 'label_ar': BAND_AR[lab], 'count': c, 'from': idx, 'to': idx + c})
            idx += c
        sd['rows'] = rows
        sd['rows_source'] = rows_source
        sd['lineup_order'] = order
        if notes:
            sd['rows_note'] = ','.join(notes)
        agree = sum(1 for p in starters
                    if p.get('row_index') and 0 < p['row_index'] <= len(rows)
                    and (p.get('position') or '') == rows[p['row_index'] - 1]['position'])
        sd['rows_consistency'] = {'agree': agree, 'of': len(starters)}
    return fixture


def null_empty(obj):
    """Clean every string field, recursively: strip control characters, trim, null the empties.

    Two defects this closes, both found on real cards:
      - a source that answers with "" has told us nothing, and "" slips past every downstream
        test written for null;
      - a source can append a control character to a name (one player's name ended in a tab),
        which renders as a missing-glyph box on the card. Trimmed here, so no renderer has to
        defend against it.
    """
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, str):
                v = re.sub(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]', ' ', v)
                v = re.sub(r'\s+', ' ', v).strip()
                obj[k] = v or None
            else:
                null_empty(v)
    elif isinstance(obj, list):
        for v in obj:
            null_empty(v)
    return obj
