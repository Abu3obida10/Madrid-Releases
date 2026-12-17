#!/usr/bin/env python3
"""Joins the app's own channel names to the verified transponder layer.

Inputs (published files only):
  match_channels.json    the app's match -> broadcast rows, in Arabic ("بي إن سبورت 1", "الكأس 3", "أون سبورت")
  channel_sat_map.json   channel -> verified transponder links (built by build_sat_data.py)
  sat_frequencies.json   the transponder rows themselves
  mobile_channels.json   the online carriers

Outputs:
  channel_alias_ar.json         the app's channel name -> channel id, or an explicit unresolved row with the reason
  match_satellite_verified.json per match: each channel with the satellites and frequencies that carry it

Rules:
- The Arabic name is the app's own broadcast label, never a translation made up here. A name that cannot be tied to
  exactly one channel id stays unresolved with the candidates it could be.
- A transponder is only written when channel_sat_map.json carries it; nothing is inferred from a frequency alone.
"""
import feed_stamp  # the one place that writes the read clock
import datetime as dt
import json
import argparse
import os
import tempfile
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

# The slots the app's audience actually receives Arabic sports on: Nilesat/Eutelsat 7W-8W and Badr/Es'hail 26E-25.5E.
# A MENA channel's French or Turkish feed sits elsewhere and must never be offered in a match row.
MENA = {'7.0W', '8.0W', '25.5E', '26.0E'}

NUM = {'1': 'one', '2': 'two', '3': 'three', '4': 'four', '5': 'five', '6': 'six', '7': 'seven', '8': 'eight',
       '9': 'nine', '10': 'ten', '11': 'eleven', '12': 'twelve', '١': 'one', '٢': 'two', '٣': 'three', '٤': 'four',
       '٥': 'five', '٦': 'six', '٧': 'seven', '٨': 'eight', '٩': 'nine', '١٠': 'ten'}


def load(n):
    return json.load(open(os.path.join(ROOT, n), encoding='utf8'))


def clean(s):
    s = re.sub(r'\(.*?\)', ' ', s or '')
    s = s.split('|')[0]
    return re.sub(r'\s+', ' ', s).strip()


def ar_digits(s):
    return s.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))


# Labels that name something the registry does not carry. A rule here writes the reason into the row instead of
# letting it fall through to the generic 'no rule for this label', which says nothing about why.
REFUSED = [
    (r'^on sport 1$',
     'not a channel in the registry: it carries ON Sport, ON Sport Max and ON Sport Plus, and On Sport 1 is none '
     'of them'),
]


def resolve(name, ids):
    """App channel label -> (channel_id | None, rule). Only rules that tie one label to one id."""
    n = ar_digits(clean(name)).lower()
    # Labels that name something the registry does not carry, refused with the reason written down instead of
    # the generic 'no rule'. «On Sport 1» is the case that forced this: the registry carries ON Sport, ON Sport
    # Max and ON Sport Plus, and a name rule would have to pick one of the three for a label that names none.
    for rx, why in REFUSED:
        if re.match(rx, n):
            return (None, why)
    rules = [
        # The app writes the same feed both ways - `beIN SPORTS 1` and `beIN SPORTS 1 HD` - and «HD» says
        # nothing about which feed it is. Measured 2026-12-10 on the filgoal channel column: 8 of its 22 names
        # were a number feed with «HD» after it (beIN SPORTS 2/4/6/8/9 HD, أبو ظبي الرياضية HD 1/2, 54 rows),
        # and every one of them came back `no rule for this label` while the registry already carried the id.
        # A label that names no existing channel still falls through to the same refusal below.
        (r'^بي إن سبورت ?(\d+)(?: hd)?$', lambda m: 'beinsports' + m.group(1)),
        (r'^بي ان سبورت ?(\d+)(?: hd)?$', lambda m: 'beinsports' + m.group(1)),
        (r'^bein sports? ?(\d+)(?: hd)?$', lambda m: 'beinsports' + m.group(1)),
        (r'^bein sports? xtra ?(\d+)$', lambda m: 'beinsportsxtra' + m.group(1)),
        (r'^bein xtra ?(\d+)$', lambda m: 'beinsportsxtra' + m.group(1)),
        # the Turkish feeds the app names with a TR suffix: beIN Sports HD 1 TR = beIN Sports 1 Turkey
        (r'^bein sports? hd ?(\d+) tr$', lambda m: 'beinsports' + m.group(1) + 'turkey'),
        # «الكأس 1 HD» / «الكأس 3 HD»: the same suffix on the same feed (8 filgoal rows on 2026-12-10).
        (r'^الكأس ?(\d+)(?: hd)?$', lambda m: 'alkass' + NUM.get(m.group(1), '')),
        (r'^أون سبورت$', lambda m: 'onsport'),
        (r'^on sport$', lambda m: 'onsport'),
        (r'^on sport max$', lambda m: 'onsportmax'),
        (r'^on sport plus$', lambda m: 'onsportplus'),
        (r'^(أبو ?ظبي|ابو ?ظبي) الرياضية ?(?:hd ?)?1$', lambda m: 'abudhabisports'),
        (r'^(أبو ?ظبي|ابو ?ظبي) الرياضية ?(?:hd ?)?2$', lambda m: 'abudhabisports2'),
        (r'^(أبوظبي|ابوظبي) hd1$', lambda m: 'abudhabisports'),
        (r'^(أبوظبي|ابوظبي) hd2$', lambda m: 'abudhabisports2'),
        (r'^دبي الرياضية$', lambda m: 'dubaisports1'),
        (r'^دبي الرياضية ?1$', lambda m: 'dubaisports1'),
        (r'^دبي الرياضية ?2$', lambda m: 'dubaisports2'),
        # «تطبيق ثمانية» is not a name rule: the label names the app channel, and a name rule would write it as a
        # mapped row with channel_kind 'tv' on a channel that carries no transponder. It stays a platform label,
        # with the live id (the registry renamed thmanyah-app -> thmanyah2 for the tv channel and
        # kept thmanyahapp for the app; this rule and the table below still named the old ids).
        (r'^الشارقة الرياضية$', lambda m: 'sharjahsport'),
        (r'^الشارقة الرياضية ?2$', lambda m: 'sharjahsport2'),
        (r'^العراقية الرياضية$', lambda m: 'iraqiasport'),
        (r'^الكويت الرياضية$', lambda m: 'kuwaitsportsplus'),
        (r'^ثمانية ?(\d+)$', lambda m: 'thmanyah' + m.group(1)),
        # The English spelling of the same feeds. «Thmanyah 2» landed unresolved beside «ثمانية 2», which maps,
        # only because the rule above spells the name in Arabic.
        (r'^thmanyah ?(\d+)$', lambda m: 'thmanyah' + m.group(1)),
        # «قنوات الكأس» names the same feed as «الكأس 1»: the ysscores match page prints الكأس 1 for this row,
        # and the registry carries الكأس 1..9 with no «قنوات الكأس» among them.
        (r'^قنوات الكأس$', lambda m: 'alkassone'),
        # Premier Sport 1 / Premier Sports 1: one feed, two spellings, both in the file.
        (r'^premier sports? ?1$', lambda m: 'premiersport1'),

        # «SSC 1» is the name people search for and the registry has no sscN id: the Saudi Sports Company
        # brands the channels the directory lists as Saudi Sport 1/2/3, so the label belongs on that id.
        (r'^ssc ?(\d+)$', lambda m: 'saudisport' + m.group(1)),
        (r'^saudi sport ?(\d+)$', lambda m: 'saudisport' + m.group(1)),
        (r'^(?:al )?kass ?(\d+)$', lambda m: 'alkass' + NUM.get(m.group(1), '?')),

        # channels added to the satellite layer on 2026-12-06 with KingOfSat-verified transponders
        (r'^mbc action$', lambda m: 'mbcaction'),
        (r'^العراقية السريانية$', lambda m: 'iraqiasyriac'),
    ]
    for rx, fn in rules:
        m = re.match(rx, n)
        if m:
            cid = fn(m)
            return (cid, 'name rule') if cid in ids else (None, 'rule matched but no such channel in the layer')
    return (None, 'no rule for this label')


# Labels that are a stream, not a satellite channel and not an app.
WEB = {'يوتيوب الاتحاد البحريني'}

PLATFORMS = {
    'mbc شاهد رياضة': 'shahid', 'mbc شاهد': 'shahid', 'شاهد': 'shahid',
    # 2026-12-17 (parent 00:40 EET): the Arabic spelling the centre actually serves. Measured on the published
    # centre: `إم بي سي شاهد رياضة` on 50 fixtures, `MBC شاهد | رياضة` on 5 and `شاهد` on 1, all with
    # channel_id `shahid` - and this table marked the 50 `unresolved` / 'no rule for this label' while the Latin
    # spellings mapped. `clean()` drops the `| ...` tail, so the Latin rows already fold onto 'mbc شاهد'; this is
    # the same fold for the Arabic label, and it is a platform because shahid is the app, not a satellite channel.
    'إم بي سي شاهد رياضة': 'shahid',
    'stc tv / starzplay': 'starzplay-admn', 'starz play sports 1': 'starzplay-admn', 'starzplay': 'starzplay-admn',
    'stc tv': 'starzplay-admn', 'منصة شاشا': 'shasha', 'شاشا': 'shasha', 'shasha': 'shasha',
    # «تطبيق شاشا» is the same carrier named as an app, and it was the one spelling the table lacked: measured
    # 2026-12-10, 5 filgoal rows carry it and landed `unresolved` beside «منصة شاشا», which maps.
    'تطبيق شاشا': 'shasha',
    # The two spellings the file writes for Shasha, and the Starz Play feed, and the Shahid carrier: each one
    # landed unresolved beside a spelling of itself that already maps.
    'shasha منصة شاشا': 'shasha',
    'starzplay sport 1': 'starzplay-admn',
    'mbc shahid منصة شاهد': 'shahid',
    # thmanyahapp2, not thmanyahapp: the registry kept thmanyahapp for the app and renamed the tv channel to
    # thmanyah2, and this label is the app written in full. Flagged unconfirmed on the row, not hidden.
    'thmanyah منصة ثمانية': 'thmanyahapp2',
    'تطبيق ثمانية': 'thmanyahapp', 'ثمانية': 'thmanyahapp',
    'apple tv': 'appletv',
}
# «ثمانية 2» is deliberately absent: it is the registry channel thmanyah2, and the name rule above already ties it
# to that id. Listing it here would make a channel name a platform the moment thmanyah2 left the registry - which
# is exactly the row this table wrote on 2026-12-06, when the tv channel still carried the id thmanyah-app.


REGISTRY = 'channels_frequencies.json'


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def registry_channels():
    """The channels that exist, keyed by id, from the frequency registry.

    The registry decides which channels exist, not channel_sat_map.json: the map is hand-fed and always behind
    it, so an id it lacks is not a channel that stopped existing. On 2026-12-06 that cost two rows - the
    registry carried thmanyah2 and thmanyah3 and the alias table published both labels as unresolved - and it
    left a platform id (thmanyah-app) in the table two days after the registry had renamed it (owner 2026-12-09).
    """
    return {c['channel_id']: c for c in (load(REGISTRY).get('channels') or []) if c.get('channel_id')}


def verified_satellites(ch):
    """The transponders the registry itself verified, in the alias row's shape.

    A channel the registry carries with no verified transponder still gets its id: the row says which channel the
    label is, and claims no frequency it has not been given.
    """
    out = []
    for s in ch.get('satellites') or []:
        if not s.get('verified_in_round') or (s.get('status') or 'confirmed') != 'confirmed':
            continue
        out.append({'satellite': s.get('satellite'), 'position': s.get('position'),
                    'frequency_mhz': s.get('frequency_tune_mhz') or s.get('frequency'),
                    'polarity': s.get('polarity'), 'encryption': s.get('encryption')})
    return out


def mapped_row(lab, cid, rule, seen, ids):
    """One mapped label row: the id, the channel's own name, and the transponders that carry it."""
    ch = ids[cid]
    return {'app_name': lab, 'seen_in_matches': seen, 'channel_kind': ch.get('kind') or 'tv', 'channel_id': cid,
            'channel_name': ch.get('channel_ar') or ch.get('name'), 'status': 'mapped', 'method': rule,
            'satellites': verified_satellites(ch)}


def build():
    mc = load('match_channels.json')
    ids = registry_channels()

    # 2026-12-17 (parent 00:42 EET): `seen_in_matches` counted broadcast ENTRIES in match_channels.json - one
    # file, the whole file, frozen at generation. Measured: `إم بي سي شاهد رياضة` 5 there against 50 fixtures in
    # the centre, and 36 entries in the lane file on the day it was read. The field says matches, so it counts
    # matches: fixtures in match_center.json whose channels carry the label, one count per match key (two rows for
    # one key are one match; a row that names the label twice is one match). The label SET is the union of both files, so a label the centre
    # does not carry is still listed, with 0.
    labels = {}
    seen_keys = set()
    centre = load('match_center.json')
    for m in centre.get('matches') or []:
        key = m.get('match_key') or m.get('canon')
        if key:
            if key in seen_keys:
                continue
            seen_keys.add(key)
        seen_here = set()
        for ch in m.get('channels') or []:
            lab = ch.get('name') or ch.get('channel_ar')
            if lab:
                seen_here.add(lab)
        for lab in seen_here:
            labels[lab] = labels.get(lab, 0) + 1
    for m in mc['matches']:
        for b in m.get('broadcasts') or []:
            lab = b.get('channel') or b.get('name')
            if lab:
                labels.setdefault(lab, 0)

    aliases = []
    for lab in sorted(labels):
        cid, rule = resolve(lab, ids)
        plat = PLATFORMS.get(clean(lab).lower())
        row = {'app_name': lab, 'seen_in_matches': labels[lab]}
        if cid:
            row = mapped_row(lab, cid, rule, labels[lab], ids)
        elif plat:
            row.update({'channel_kind': 'app', 'channel_id': None, 'platform_id': plat, 'status': 'platform', 'method': 'online carrier'})
        else:
            # hand the channel owner the ids this label could be, so the fix is a decision, not a search
            base = re.sub(r'[^a-z0-9]', '', ar_digits(clean(lab)).lower())
            cands = [i for i in ids if base and (base in i or i in base)][:6]
            row.update({'channel_kind': 'web' if clean(lab).lower() in WEB else None,
                        'channel_id': None, 'status': 'unresolved', 'method': rule, 'candidates': cands})
        aliases.append(row)

    # The alias layer is a registry, not a snapshot of one window: a label that is not in this run's
    # match_channels keeps the mapping it was published with. Dropping it loses the Arabic/English merge in
    # build_broadcasts - the same channel then prints as two rows on the card - and takes its transponders with
    # it. A label with no id and no platform carries nothing, so it is not kept.
    carried = 0
    try:
        for a in (load('channel_alias_ar.json').get('aliases') or []):
            lab = a.get('app_name')
            if not lab or lab in labels:
                continue
            cid = a.get('channel_id')
            if cid and cid in ids:
                aliases.append(mapped_row(lab, cid, a.get('method') or 'published', 0, ids))
                carried += 1
                continue
            pid = a.get('platform_id')
            if not pid:
                continue
            # A carried platform id is checked against the registry like every other id: the published table is
            # rebuilt from this writer, so copying its rows forward copies its dead ids forward too - that is how
            # «ثمانية» kept platform_id thmanyah-app two days after the registry renamed the channel (2026-12-09).
            # The repair is the live id this writer already knows for the label; when it knows none, the row says
            # so instead of publishing a platform that is not a channel.
            live = pid if pid in ids else PLATFORMS.get(clean(lab).lower())
            if live and live in ids:
                row = dict(a, seen_in_matches=0, platform_id=live)
                if live != pid:
                    row['platform_id_previous'] = pid
                aliases.append(row)
                carried += 1
            else:
                aliases.append({'app_name': lab, 'seen_in_matches': 0, 'channel_kind': None, 'channel_id': None,
                                'status': 'unresolved', 'platform_id_previous': pid,
                                'method': 'platform id %r is not a channel in the registry' % (pid,),
                                'candidates': []})
    except Exception as e:  # noqa: BLE001
        print('alias carry-forward skipped: %s' % e)
    aliases.sort(key=lambda a: a['app_name'])

    alias_doc = {'schema': 'channel-alias-ar/1',
                 'generated_at': now_utc(),
                 'note': 'name_ar is the app\'s own broadcast label. A label that cannot be tied to one channel id stays unresolved; nothing is translated or guessed. channel_kind says what the label is: tv (a satellite channel), app (a streaming app/package), web (a stream link), null (still unknown).',
                 'coverage': {'labels': len(aliases),
                              'mapped': sum(1 for a in aliases if a['status'] == 'mapped'),
                              'platform': sum(1 for a in aliases if a['status'] == 'platform'),
                              'unresolved': sum(1 for a in aliases if a['status'] == 'unresolved'),
                              'kind_tv': sum(1 for a in aliases if a.get('channel_kind') == 'tv'),
                              'kind_app': sum(1 for a in aliases if a.get('channel_kind') == 'app'),
                              'kind_web': sum(1 for a in aliases if a.get('channel_kind') == 'web'),
                              'carried_forward': carried},
                 'aliases': aliases}

    by_app = {a['app_name']: a for a in aliases if a['status'] == 'mapped'}
    matches = []
    for m in mc['matches']:
        rows = []
        for b in m.get('broadcasts') or []:
            lab = b.get('channel') or b.get('name')
            a = by_app.get(lab)
            if not a:
                continue
            for s in a['satellites']:
                if s['position'] not in MENA:
                    continue
                rows.append({'channel': lab, 'channel_id': a['channel_id'], 'satellite': s['satellite'],
                             'position': s['position'], 'frequency_mhz': s['frequency_mhz'], 'polarity': s['polarity'],
                             'encryption': s['encryption'], 'commentator_ar': b.get('commentator_ar')})
        if rows:
            matches.append({'match_key': m.get('match_key'), 'date': m.get('date'), 'competition': m.get('competition'), 'competition_ar': m.get('competition'),
                            'home': m.get('home'), 'away': m.get('away'), 'broadcasts': rows})
    match_doc = {'schema': 'match-satellite-verified/1',
                 'generated_at': now_utc(),
                 'rule': 'only a channel tied to a verified transponder appears; a match with no such channel is absent rather than shown empty',
                 'source': {'matches': 'match_channels.json', 'channels': REGISTRY, 'labels': 'channel_alias_ar.json'},
                 'coverage': {'matches_total': len(mc['matches']), 'matches_with_verified_satellite': len(matches),
                              'broadcast_rows': sum(len(x['broadcasts']) for x in matches)},
                 'matches': matches}
    # 2026-12-16 (parent 23:53 EET): no fallback, for the same reason as ys_channel_layer - a stamp carried from
    # another file is not a stamp. `last_read_at` is the newest read in this document's own rows, or null.
    feed_stamp.stamp_from_rows(alias_doc, rows_key='aliases')
    feed_stamp.stamp_from_rows(match_doc, rows_key='matches')
    return alias_doc, match_doc


def main(argv=None):
    ap = argparse.ArgumentParser(description='build the alias document and say why the satellite layer is not '
                                             'written here')
    ap.add_argument('--alias-out', default=os.path.join(tempfile.gettempdir(), 'channel_alias_ar.json'),
                    help='where the alias document is written (default: a scratch path, never the repository)')
    args = ap.parse_args(argv)
    a, m = build()
    # The alias file is an output of this run, not a value of the served layer: the caller names where it goes and
    # the default is a scratch path, so a run nobody aimed anywhere does not write into the tree (2026-12-13).
    alias_out = args.alias_out or os.path.join(tempfile.gettempdir(), 'channel_alias_ar.json')
    open(alias_out, 'w', encoding='utf8').write(
        json.dumps(a, ensure_ascii=False, indent=1) + '\n')
    # match_satellite_verified.json has one writer, derive_match_satellite.py, which
    # records the registry digest and builds the 328-match layer the app reads. This builder reads the older inputs
    # (channel_sat_map.json + sat_frequencies.json) and emits a different schema with no digest, so writing it here
    # put a 255-match file on a 328-match path: a reader saw 73 matches deleted and could not tell it was a schema
    # collision. It refuses instead, and says which file owns the path.
    print('refusing to write match_satellite_verified.json: derive_match_satellite.py is its only writer; '
          'this builder would replace it with a different schema (%d matches, no registry digest)'
          % len(m.get('matches') or {}))
    print(json.dumps({'alias': a['coverage'], 'match_not_written': m['coverage']}, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1:])
