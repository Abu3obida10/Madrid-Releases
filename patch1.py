import re
p = '/tmp/mr5/scripts/channel_merge.py'
s = open(p, encoding='utf-8').read()

# 1) app_feed: stop gap-filling only; contribute every row it carries, flagged authoritative.
old_gate = """        if any(b.get('channel') for b in m.get('broadcasts') or []) or any(
                p.get('channel') for p in m.get('pairs') or []):
            continue  # the file already carries a channel: this layer would only echo it back
        out.setdefault(k, []).append({'platform': None, 'channel': c['channel_ar'],
                                      'commentator': c.get('commentator_ar')})"""
new_gate = """        out.setdefault(k, []).append({'platform': None, 'channel': c['channel_ar'],
                                      'commentator': c.get('commentator_ar'),
                                      'authoritative': True})"""
assert old_gate in s
s = s.replace(old_gate, new_gate)

# 2) merge_match: the app's layer wins a disagreement; the losing value stays as a variant.
old_head = """    keyed = {}
    for src, recs in recs_by_source.items():
        for rec in recs:
            ch, com = rec.get('channel'), rec.get('commentator')
            cid = ids.get(norm(ch)) if ch else None
            plat = rec.get('platform')
            k = (norm(plat) or None, cid or norm(ch) or '')
            if not k[1]:
                continue
            slot = keyed.setdefault(k, {'platform': plat, 'channel': None, 'channel_id': cid,
                                        'com': [], 'ch': []})
            if ch:
                slot['ch'].append((src, ch))
            if com:
                slot['com'].append((src, com))"""
new_head = """    keyed = {}
    for src, recs in recs_by_source.items():
        for rec in recs:
            ch, com = rec.get('channel'), rec.get('commentator')
            cid = ids.get(norm(ch)) if ch else None
            plat = rec.get('platform')
            k = (norm(plat) or None, cid or norm(ch) or '')
            if not k[1]:
                continue
            slot = keyed.setdefault(k, {'platform': plat, 'channel': None, 'channel_id': cid,
                                        'com': [], 'ch': [], 'auth': []})
            if rec.get('authoritative'):
                slot['auth'].append(src)
            if ch:
                slot['ch'].append((src, ch))
            if com:
                slot['com'].append((src, com))"""
assert old_head in s
s = s.replace(old_head, new_head)

old_pick = """        cand = [v for _, v in sum(ch_vals.values(), [])]
        channel = next((v for v in cand if arabic(v)), max(ch_vals.values(), key=len)[0][1]) if cand else None
        com = max(com_vals.values(), key=len)[0][1] if com_vals else None
        row = {
            'platform': slot['platform'],
            'channel': channel,
            'channel_id': slot['channel_id'],
            'commentator_ar': com,
            'state': 'disputed' if len(com_vals) > 1 else (
                'confirmed' if (len(slot['ch']) + len(slot['com'])) > 1 else 'single'),
        }
        if len(com_vals) > 1:
            row['commentator_variants'] = sorted({v for _, v in sum(com_vals.values(), [])})"""
new_pick = """        auth = set(slot['auth'])
        def pick(vals):
            # owner 2026-12-07: a value the app's own published layer carries is the one served; a
            # source that disagrees is recorded as disputed and never strips the app's value.
            for src, v in sum(vals.values(), []):
                if src in auth:
                    return v
            return None
        cand = [v for _, v in sum(ch_vals.values(), [])]
        channel = pick(ch_vals) or (
            next((v for v in cand if arabic(v)), max(ch_vals.values(), key=len)[0][1]) if cand else None)
        com = pick(com_vals) or (max(com_vals.values(), key=len)[0][1] if com_vals else None)
        # an echo of our own published value is not a second source agreeing, so it never confirms.
        agreeing = [x for x in slot['ch'] + slot['com'] if x[0] not in auth]
        other_com = {v for src, v in sum(com_vals.values(), []) if v != com}
        row = {
            'platform': slot['platform'],
            'channel': channel,
            'channel_id': slot['channel_id'],
            'commentator_ar': com,
            'state': 'disputed' if other_com else (
                'confirmed' if len(agreeing) > 1 else 'single'),
        }
        if other_com:
            row['commentator_variants'] = sorted({com} | other_com)"""
assert old_pick in s
s = s.replace(old_pick, new_pick)

open(p, 'w', encoding='utf-8').write(s)
print('patched')
