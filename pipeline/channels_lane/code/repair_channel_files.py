"""One channel, one frequency per satellite position, one name, one block.

Takes the two published files and writes repaired copies plus a log of every change:

  channels_frequencies.json  -> channels_frequencies_repaired.json
      A channel that lists two transponders on the SAME position (ON Sport Plus: 11977 V and 12015 V on 7.0W)
      is one line too many on the screen. The strongest line stays, the other is moved to the channel's
      `frequency_dropped` list with its frequency, satellite, sources, status and the reason. Lines on
      DIFFERENT positions are real coverage (beIN on 26.0E and 8.0W) and are never touched.

  match_channels.json        -> match_channels_repaired.json
      The same channel_id appearing twice in one match's pairs[] is one block too many; the entry carrying more
      sources (then more tags) stays. The displayed `channel` becomes the registry's Arabic name, and the name it
      had is kept in `channel_ledger_name` so identity and logo lookups still find it.

Criterion for keeping a transponder line, in order:
  1 primary_line   2 status confirmed > recorded > anything else   3 more sources   4 stated tune value over a
  measured one   5 lower frequency (last tie-break, and it is written into the log)

Nothing is deleted silently: every dropped line and every renamed entry is in the log, with its source text.
"""
import json
import re
import sys
import unicodedata

REG_IN = '/tmp/feed/channels_frequencies.json'
MCH_IN = '/tmp/feed/match_channels.json'
REG_OUT = '/downloads/channels_frequencies_repaired.json'
MCH_OUT = '/downloads/match_channels_repaired.json'
LOG_OUT = '/downloads/channel_repair_log.json'

STATUS_RANK = {'confirmed': 3, 'recorded': 2}


def line_key(line):
    tune = 1 if line.get('frequency_tune_kind') == 'stated' else 0
    try:
        freq = float(line.get('frequency') or 0)
    except (TypeError, ValueError):
        freq = 0.0
    return (
        0 if line.get('primary_line') else 1,
        -STATUS_RANK.get(line.get('status'), 1),
        -(line.get('source_count') or 0),
        -tune,
        freq,
    )


def repair_registry(reg, log):
    for ch in reg.get('channels') or []:
        sats = ch.get('satellites') or []
        if len(sats) < 2:
            continue
        by_pos = {}
        for s in sats:
            by_pos.setdefault(s.get('position'), []).append(s)
        keep, dropped = [], []
        for pos, lines in by_pos.items():
            if len(lines) < 2:
                keep.extend(lines)
                continue
            ordered = sorted(lines, key=line_key)
            keep.append(ordered[0])
            for gone in ordered[1:]:
                dropped.append({
                    'position': pos,
                    'satellite': gone.get('satellite'),
                    'frequency': gone.get('frequency'),
                    'polarity': gone.get('polarity'),
                    'symbol_rate': gone.get('symbol_rate'),
                    'fec': gone.get('fec'),
                    'status': gone.get('status'),
                    'source_count': gone.get('source_count'),
                    'sources': gone.get('sources'),
                    'note': gone.get('note'),
                    'kept_frequency': ordered[0].get('frequency'),
                    'kept_satellite': ordered[0].get('satellite'),
                    'reason_ar': 'قناة واحدة = تردد واحد على نفس القمر. السطر ده اتشال من العرض والقيمة وسورسها محفوظين هنا',
                    'criterion': 'primary_line ثم status ثم عدد المصادر ثم قيمة ضبط منشورة ثم التردد الأقل',
                })
        if not dropped:
            continue
        keep.sort(key=lambda s: (s.get('position') or '', line_key(s)))
        ch['satellites'] = keep
        ch['frequency_dropped'] = dropped
        log['registry'].append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'), 'dropped': dropped})


def repair_match_channels(mch, reg, log):
    ar_name = {c.get('channel_id'): c.get('channel_ar') for c in (reg.get('channels') or []) if c.get('channel_ar')}
    for m in mch.get('matches') or []:
        pairs = m.get('pairs') or []
        if not pairs:
            continue
        by_id, order = {}, []
        for p in pairs:
            cid = (p.get('channel_id') or '').strip()
            if not cid:
                # A pair with no channel_id is a foreign channel the registry never resolved. Two of them are
                # different channels, not a duplicate - unless they carry the same name, which is a real repeat.
                name = ' '.join((p.get('channel') or '').lower().split())
                if name and any(' '.join((q.get('channel') or '').lower().split()) == name
                                for q in order if not (q.get('channel_id') or '').strip()):
                    log['match_channels'].append({'match_key': m.get('match_key'), 'channel_id': None,
                                                  'dropped_channel': p.get('channel'), 'kept_channel': p.get('channel')})
                    continue
                order.append(p)
                continue
            if cid not in by_id:
                by_id[cid] = p
                order.append(p)
            else:
                have, new = by_id[cid], p
                # an Arabic name beats an English one: the screen prints this field, and the ledger name is kept
                # beside it either way. Then the entry that carries more sources, then more tags.
                def score(x):
                    name = x.get('channel') or ''
                    return (1 if any(ch in '\u0600\u06FF' or '\u0600' <= ch <= '\u06ff' for ch in name) else 0,
                            len(x.get('sources') or []), len(x.get('tags') or []))
                if score(new) > score(have):
                    order[order.index(have)] = new
                    by_id[cid] = new
                    gone = have
                else:
                    gone = new
                log['match_channels'].append({'match_key': m.get('match_key'), 'channel_id': cid,
                                              'dropped_channel': gone.get('channel'),
                                              'kept_channel': by_id[cid].get('channel')})
        if len(order) != len(pairs):
            m['pairs'] = order
        renamed = 0
        for p in order:
            a = ar_name.get((p.get('channel_id') or '').strip())
            cur = (p.get('channel') or '').strip()
            if a and cur and cur != a:
                p['channel_ledger_name'] = cur
                p['channel'] = a
                renamed += 1
            if a:
                p['channel_name_lang'] = 'ar'
        if renamed:
            log['names_switched'] += renamed


SCOPE_FIXES = {
    # 2026-12-14 (parent): a British channel on Astra 28.2E was published as an Arabic one, and the Arabic scope is
    # what the card and the filters read. The registry says what it is; the row is corrected to the registry's
    # vocabulary (`local` is the domestic broadcaster, `arabic` an Arabic-language channel) and the correction is
    # written on the row so nobody has to guess why it changed.
    'skysportsarena': {'broadcast_scope': 'local', 'channel_kind': 'tv', 'platform': None,
                       'scope_fixed_because': 'Sky Sports+ is a British channel (Astra 28.2E), not an Arabic one'},
}


def fix_scopes(mch, log):
    fixed = []
    for m in mch.get('matches') or []:
        for p in m.get('pairs') or []:
            fix = SCOPE_FIXES.get((p.get('channel_id') or '').strip())
            if not fix:
                continue
            was = p.get('broadcast_scope')
            if was == fix['broadcast_scope']:
                continue
            p.update(fix)
            p['broadcast_scope_previous'] = was
            fixed.append({'match_key': m.get('match_key'), 'channel_id': p.get('channel_id'),
                          'channel': p.get('channel'), 'scope': '%s -> %s' % (was, fix['broadcast_scope'])})
    log['scope_fixed'] = fixed


def fold_name(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = (s.replace('\u0623', '\u0627').replace('\u0625', '\u0627').replace('\u0622', '\u0627')
          .replace('\u0649', '\u064a').replace('\u0629', '\u0647'))
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s.lower())


def bind_channel_ids(mch, reg, log):
    """A pair that names a channel but carries no channel_id is bound when the name resolves to exactly one channel.

    Owner 2026-12-14 (parent): 19 pairs named a channel and carried no id. A name that folds to exactly one
    registry channel is bound and the row says where the id came from. A name that could be more than one channel
    (a network name, a family label, «بي إن سبورت HD») is left as it is and marked `channel_id_state`, so it is
    visibly unresolved instead of silently wrong. Nothing is guessed from a partial match.
    """
    by = {}
    for c in reg.get('channels') or []:
        names = [c.get('channel_ar'), c.get('channel_id')] + list(c.get('aliases_ar') or []) + list(c.get('aliases') or [])
        for n in names:
            if n:
                by.setdefault(fold_name(n), set()).add(c.get('channel_id'))
    meta_by = {}
    for c in reg.get('channels') or []:
        meta_by[c.get('channel_id')] = {'children': []}
    for c in reg.get('channels') or []:
        cid = c.get('channel_id') or ''
        folded = fold_name(c.get('channel_ar') or '')
        if not folded:
            continue
        for other in reg.get('channels') or []:
            ocid = other.get('channel_id') or ''
            if ocid == cid or not other.get('satellites'):
                continue
            if fold_name(other.get('channel_ar') or '').startswith(folded) and len(folded) >= 6:
                meta_by.setdefault(cid, {'children': []})['children'].append(ocid)
    bound, ambiguous, unresolved = [], [], []
    for m in mch.get('matches') or []:
        for p in m.get('pairs') or []:
            if (p.get('channel_id') or '').strip() or not (p.get('channel') or '').strip():
                continue
            hits = sorted(x for x in by.get(fold_name(p['channel']), set()) if x)
            if not hits:
                # a name that carries a Latin prefix («Thmanyah منصة ثمانية») or a quality tag («بي إن سبورت HD»)
                # is asked again by its Arabic segment only: «بي إن سبورت» is the beIN family, so it comes back
                # with eight candidates and is marked ambiguous - never bound to one of them.
                seg = ' '.join(re.findall(r'[\u0621-\u064a][\u0621-\u064a0-9\u0660-\u0669\s]*', p['channel'])).strip()
                if seg and fold_name(seg) != fold_name(p['channel']):
                    hits = sorted(x for x in by.get(fold_name(seg), set()) if x)
            rec = {'match_key': m.get('match_key'), 'channel': p.get('channel')}
            # a hit that is a FAMILY row (the network itself, no transponder, with its own channels beside it) is
            # not the channel the row names: «بي إن سبورت HD» is not «بي إن سبورت». It is marked ambiguous with the
            # family's members as candidates instead of binding the row to the parent.
            if len(hits) == 1:
                meta = meta_by.get(hits[0]) or {}
                kids = [c for c in meta.get('children') or []]
                if kids:
                    p['channel_id_state'] = 'ambiguous_name'
                    p['channel_id_candidates'] = kids
                    ambiguous.append(dict(rec, candidates=kids))
                    continue
            if len(hits) == 1:
                p['channel_id'] = hits[0]
                p['channel_id_source'] = 'repair: exact registry name'
                p['channel_id_state'] = 'bound_by_exact_name'
                bound.append(dict(rec, channel_id=hits[0]))
            elif len(hits) > 1:
                p['channel_id_state'] = 'ambiguous_name'
                p['channel_id_candidates'] = hits
                ambiguous.append(dict(rec, candidates=hits))
            else:
                p['channel_id_state'] = 'unresolved_name'
                unresolved.append(rec)
    log['ids_bound'] = bound
    log['ids_ambiguous'] = ambiguous
    log['ids_unresolved'] = unresolved


def mark_pending_channel(mch, log):
    """A match whose commentator is announced and that carries no channel says so on the row.

    Owner 2026-12-14 (parent): a commentator without a channel is impossible on the screen - a commentator
    commentates on a channel. Where the channel is not published yet the row carries `pending_channel`, so the
    screen can print «القناة مش معلنة» and the row closes itself when the channel arrives, instead of the screen
    showing a commentator over an empty list.
    """
    marked = []
    for m in mch.get('matches') or []:
        if (m.get('commentator_state') or '') != 'announced':
            continue
        if any((p.get('channel') or '').strip() for p in (m.get('pairs') or [])):
            continue
        if m.get('channel_state') == 'pending_channel':
            continue
        m['channel_state'] = 'pending_channel'
        m['channel_state_ar'] = 'القناة مش معلنة'
        marked.append({'match_key': m.get('match_key'), 'home': m.get('home'), 'away': m.get('away')})
    log['pending_channel_marked'] = marked


def verify(reg, mch):
    same_pos = []
    for ch in reg.get('channels') or []:
        pos = {}
        for s in ch.get('satellites') or []:
            pos[s.get('position')] = pos.get(s.get('position'), 0) + 1
        if any(v > 1 for v in pos.values()):
            same_pos.append(ch.get('channel_id'))
    dup_blocks = 0
    for m in mch.get('matches') or []:
        ids = [(p.get('channel_id') or '').strip() for p in (m.get('pairs') or [])]
        ids = [i for i in ids if i]
        names = [' '.join((p.get('channel') or '').lower().split()) for p in (m.get('pairs') or [])
                 if not (p.get('channel_id') or '').strip()]
        if len(ids) != len(set(ids)) or len(names) != len(set(names)):
            dup_blocks += 1
    return {'channels_with_two_frequencies_same_position': len(same_pos), 'same_position_channels': same_pos,
            'matches_with_duplicate_channel_block': dup_blocks}


def main():
    reg = json.load(open(REG_IN, encoding='utf-8'))
    mch = json.load(open(MCH_IN, encoding='utf-8'))
    log = {'registry': [], 'match_channels': [], 'names_switched': 0}
    repair_registry(reg, log)
    repair_match_channels(mch, reg, log)
    fix_scopes(mch, log)
    bind_channel_ids(mch, reg, log)
    mark_pending_channel(mch, log)
    check = verify(reg, mch)
    out = {
        'registry_channels_touched': len(log['registry']),
        'registry_lines_dropped': sum(len(x['dropped']) for x in log['registry']),
        'match_channel_blocks_dropped': len(log['match_channels']),
        'matches_with_a_dropped_block': len({x['match_key'] for x in log['match_channels']}),
        'names_switched_to_arabic': log['names_switched'],
        'scopes_fixed': len(log['scope_fixed']),
        'channel_ids_bound': len(log['ids_bound']),
        'channel_ids_ambiguous': len(log['ids_ambiguous']),
        'channel_ids_unresolved': len(log['ids_unresolved']),
        'matches_marked_pending_channel': len(log['pending_channel_marked']),
        'after': check,
        'changes': log,
    }
    json.dump(reg, open(REG_OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(mch, open(MCH_OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(out, open(LOG_OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'changes'}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    sys.exit(main())
