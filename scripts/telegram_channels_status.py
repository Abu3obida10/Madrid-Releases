#!/usr/bin/env python3
"""One recorded state per Telegram channel the owner named, from what the lanes already measured.

Owner 2026-12-10 (parent): of the sixteen channels he listed, ten returned nothing, and nobody could say which
was dead, which was quiet, which was read and simply never publishes a fixture. This file is the answer to that
question, and it is built from the lanes' own logs rather than from a person's memory of them:

  * `pipeline/news_ticker_log.json`  posts, posts inside 24 hours, and the newest post time per channel;
  * `pipeline/telegram_ocr.json`     whether the schedule picture could be read at all;
  * `worker/madrid-live.deployed`    the handles the deployed worker fetches (the payload as deployed, byte exact);
  * `live_ticks.json`                goal events attributed to the channel in the live window;
  * `match_channels.json`            the newest fixture a channel/commentator row of that channel is dated on.

A channel is one of STATES. The state is a fact with a date on it, never a verdict on the channel's worth:
  gone      the public preview does not answer (302 or no post at all) - the account is not there
  quiet     it answers and its newest post is older than QUIET_DAYS
  read_no_yield   it posts inside the window and no row and no event came out of it
  yields    it produced at least one row or one event

Nothing is deleted here. A channel that leaves the fetch list does so in channel_merge.TG_PAUSED, with the same
measurement written on it.

Usage: telegram_channels_status.py [--write]
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'telegram_channels_status.json')
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

# Channels the owner named that are not in the fetch list at all, with the measurement that closed them.
# fixturesonsat is the one: the preview answers 200 and carries 20 posts, its newest is 2026-11-08T20:31Z, and every
# post puts a satellite frequency beside a BISS decryption key. The owner's rule is that decryption keys are never
# collected or shown, so the channel is closed rather than read for its transponders alone (owner 2026-12-10:
# «متحاولش تقراها بالتردد بس، اقفلها»).
EXCLUDED = {
    'fixturesonsat': {
        'state': 'excluded',
        'why': 'newest post 2026-11-08T20:31Z (quiet 32 days) and every post carries a BISS decryption key beside '
               'its frequency; keys are never collected or shown',
        'measured_at': '2026-12-10',
        'measured_by': 'one GET on t.me/s/fixturesonsat: 200, 20 posts on the preview',
    },
}

QUIET_DAYS = 7
# a channel row counts as a current yield only when it is dated on the day of the read: a row from last week says
# the channel once published, not that it publishes now.
ROW_FRESH_DAYS = 1
# Owner 2026-12-10 (parent): `yields` used to mean "this channel produced something" - a news headline, a goal
# event, or a channel row - and the three are not the same thing. Six channels were reported as yielding while the
# served file carried no channel row from any of them: the shape was healthy and the number was wrong. `yields` now
# means one thing only - a channel row of this channel's, on a fixture date inside ROW_FRESH_DAYS, in
# match_channels.json. A channel whose output is headlines or goal events is `news_only`, and
# `contributed_to_served_file` says yes or no per channel so a headline cannot be read as a channel.
STATES = ('gone', 'quiet', 'read_no_yield', 'news_only', 'yields')

# The list the owner sent, by handle. This is the only hand-written part: which names he named.
OWNER_LIST = ['onsidear2', 'OWSR_3', 'magicoo3', 'matches_today2', 'matches_today2317260', 'infosat44',
              'AlwanSports', 'sport_news_6', 'Offsideahdaff', 'connecttechnologyplus', 'Europaking_md26',
              'YSMSPRZ72', 'Koortk_Goals', 'FASTERGOALEGYY', 'OffsideOffside1', 'MEDIAYSMSPORTS1']


# Owner 2026-12-10 (parent): the channels that are read every cycle and produce nothing, with the measurement that
# closed them. A reader that reads and finds nothing makes the lane look alive: the shape is healthy and the rows are
# zero. Each entry carries its last post and the date it was measured, so a month from now the answer to "why is this
# not being fetched" is written down rather than recomputed.
#
# Measured with one GET each on t.me/s at 2026-12-10T13:58Z: all answered 200 with 15-20 posts, so none of them is
# dead - they publish, and what they publish is not a fixture's channel.
NOT_FETCHED = {
    # Owner 2026-12-10 (parent 15:00): OWSR_3 was the last name still being fetched for channel rows that
    # cannot produce one. Measured 2026-12-10T13:58Z, one GET on t.me/s/OWSR_3: it is live (newest post
    # 06:53:08Z, 3 posts in 24 hours) and every post is a competition list that links out to
    # live-feed.net - no fixture, no channel name, so there is nothing for a reader to place. It is not a
    # broken read and not a silent channel: it is a channel that carries a different thing.
    'OWSR_3': {
        'state': 'no_table',
        'why': 'بتنشر لستة مسابقات بتوصل لـlive-feed.net: مفيش ماتش ولا اسم قناة، فمفيش صف ممكن يطلع منها',
        'last_post_at': '2026-12-10T06:53:08Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'matches_today2': {
        # Owner 2026-12-10 (parent 15:08): closed by the measure, not by the look. Its 19 posts are subscription
        # adverts with one picture each, and the fixture table is inside the picture: the caption names the round
        # («التوقيت + القنوات الناقلة + المعلّقين») and carries no rows. Measured on the round-15 picture with
        # tesseract ara+eng: 787 characters read, and the team names come back mangled («الدرعيخ», «الشيحاء»)
        # while two lines did name a commentator the centre already knows (سليمان الشريف, راشد الدوسري) - and
        # neither line could be attached to a fixture, so `contributed` stayed 0. The eight Saudi fixtures the
        # picture covers are already in the centre with their channel (ثمانية 1 / ثمانية 2); four of them carry
        # no commentator, and a name read off a mangled line is exactly the invented value this lane must not
        # publish.
        'state': 'read_no_yield',
        'why': 'الجدول جوه صورة: القارئ بيقرا 787 حرف وبيطلّع أسماء الفرق مشوّهة، فمفيش صف بيتطابق (contributed 0)',
        'last_post_at': '2026-12-10T09:52:21Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'Europaking_md26': {
        'state': 'read_no_yield',
        'why': 'publishes goal videos, not channel names',
        'last_post_at': '2026-12-10T10:44:56Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'FASTERGOALEGYY': {
        'state': 'read_no_yield',
        'why': 'publishes religious posts, not football',
        'last_post_at': '2026-12-10T03:07:49Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'YSMSPRZ72': {
        'state': 'read_no_yield',
        'why': 'publishes player news and social-media reposts, not channel names',
        'last_post_at': '2026-12-10T11:52:45Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'onsidear2': {
        # Owner 2026-12-10 (parent 15:11): closed on the number, and the number is zero. The gap it would have
        # to fill is real - 522 of the centre's 797 rows carry no commentator, 460 of them on upcoming matches -
        # and of its twenty posts, 18 are goal clips (score, scorer, video) and 2 are pictures: not one names a
        # channel or a commentator. A reader for it would produce 0 rows by construction, so no code was
        # written. Its only content is events, and the tick lane already has three channels that produce them.
        'state': 'read_no_yield',
        'why': '20 بوست: 18 لقطة هدف (نتيجة وهداف) و2 صورة، وولا واحد بيذكر قناة أو معلق — تغطية صفر '
               'لـ522 صف بلا معلق (منهم 460 ماتش جاي)',
        'last_post_at': '2026-12-09T22:00:03Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
    'connecttechnologyplus': {
        'state': 'read_no_yield',
        # Owner 2026-12-10 (parent), in his words. An m3u8 is not a channel: it is a restream of beIN that is not
        # licensed to him, and storing one turns a public frequency into something else with a legal risk on him
        # personally. The links are never stored and the channel is out of the fetch list.
        'why': 'بتنشر لينكات ريبستريم، مش أسماء قنوات',
        'last_post_at': '2026-12-09T20:22:08Z',
        'measured_at': '2026-12-10T13:58:00Z',
    },
}


def is_not_fetched(name):
    """True when this handle was measured and closed. One place decides, so the lanes cannot disagree."""
    return str(name) in NOT_FETCHED


def load(path, default=None):
    p = path if os.path.isabs(path) else os.path.join(ROOT, path)
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def worker_handles(path=WORKER):
    """The handles inside the deployed payload's sources.js. The payload is multipart, so the module is found by
    its part header and read to the next boundary; nothing is reformatted."""
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            payload = f.read()
    except Exception:  # noqa: BLE001
        return set()
    part = re.search(r'name="sources\.js".*?\n(.*?)\n--', payload, re.S)
    body = part.group(1) if part else ''
    return set(re.findall(r'"handle"\s*:\s*"([^"]+)"', body))


def days_between(now_iso, then_iso):
    import datetime as dt
    if not then_iso:
        return None
    try:
        a = dt.datetime.strptime(now_iso[:19], '%Y-%m-%dT%H:%M:%S')
        b = dt.datetime.strptime(then_iso[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return None
    return round((a - b).total_seconds() / 86400.0, 2)


def classify(name, news, ocr, handles, ticks, last_row_date, now, paused=None):
    """The state of one channel, from the measurements. Pure: every input is a value, none is read here.

    `paused` is channel_merge.TG_PAUSED: a channel that already left the fetch list carries its own recorded
    state and that state wins, because it was measured by the lane that stopped fetching it.
    """
    n = (news or {}).get(name) or {}
    o = (ocr or {}).get(name) or {}
    in_worker = name in handles
    last_post = n.get('last_post_at')
    posts_24h = n.get('posts_24h')
    posts = n.get('posts')
    age_days = days_between(now, last_post) if last_post else None
    kept = n.get('items_kept') or 0
    row_age = days_between(now, (last_row_date.get(name) or '') + 'T00:00:00') if last_row_date.get(name) else None

    if paused and name in paused:
        state = (paused.get(name) or {}).get('state') or 'quiet'
    elif not n and not o and not in_worker:
        state = 'not_in_any_lane'
    elif n and n.get('ok') and not (posts or 0) and not last_post:
        state = 'gone'
    elif n and posts_24h is not None and posts_24h <= 0:
        # it answers and nothing came out of it inside the window: the newest post is when it last spoke
        state = 'quiet'
    elif row_age is not None and row_age <= ROW_FRESH_DAYS:
        # the only thing that counts as a yield: this channel's own row, in the served file, dated inside the window
        state = 'yields'
    elif (ticks.get(name) or 0) > 0 or kept > 0:
        # it produces headlines or goal events. Real, but not a channel row - and calling it a yield is how six
        # channels read as working while the served file carried nothing from them
        state = 'news_only'
    else:
        state = 'read_no_yield'

    row = {
        'handle': name,
        'state': state,
        'in_worker': in_worker,
        'in_github_lanes': bool(n) or bool(o),
        'posts_on_preview': posts,
        'posts_24h': posts_24h,
        'last_post_at': last_post,
        'post_age_days': age_days,
        'news_items_kept': kept,
        'goal_events_in_live_window': ticks.get(name) or 0,
        'newest_channel_row_date': last_row_date.get(name),
        'ocr_readable': o.get('readable'),
        'ocr_unreadable': o.get('unreadable'),
        'ocr_contributed': o.get('contributed'),
        # the number the report is asked for: did anything this channel produced reach the file the app reads
        'contributed_to_served_file': bool(row_age is not None and row_age <= ROW_FRESH_DAYS),
        'served_row_age_days': row_age,
    }
    return row


def tick_counts(doc):
    """How many times a handle is named in the live window's own body. A channel is credited by the event rows
    that carry it, so counting its name in the served body is the measurement the worker leaves behind."""
    raw = json.dumps(doc or {}, ensure_ascii=False)
    return {h: raw.count(h) for h in OWNER_LIST}


def newest_row_date(doc):
    """The newest fixture date a channel/commentator row of that channel is dated on."""
    out = {}
    for r in (doc or {}).get('matches') or []:
        d = r.get('date')
        for p in r.get('pairs') or []:
            for s in p.get('sources') or []:
                k = str(s).strip()
                if k in OWNER_LIST and d and (out.get(k) is None or d > out[k]):
                    out[k] = d
    return out


def build(root=ROOT):
    news = (load('pipeline/news_ticker_log.json', {}) or {})
    ocr = (load('pipeline/telegram_ocr.json', {}) or {}).get('health') or {}
    now = news.get('run_at') or (load('pipeline/telegram_ocr.json', {}) or {}).get('run_at') or ''
    rows = []
    handles = worker_handles(os.path.join(root, 'worker', 'madrid-live.deployed'))
    ticks = tick_counts(load('live_ticks.json', {}))
    last_row = newest_row_date(load('match_channels.json', {}))
    paused = getattr(channel_merge(), 'TG_PAUSED', {})
    names = {h: ((news.get('channels') or {}).get(h) or {}).get('name_ar') for h in OWNER_LIST}
    plats = platforms_for(names)
    for name in OWNER_LIST:
        row = classify(name, news.get('channels'), ocr, handles, ticks, last_row, now, paused)
        row['platform'] = plats.get(name)
        row['platform_note'] = ('the alias table names this channel as a platform' if row['platform']
                                else 'no platform in the alias table names this channel')
        rows.append(row)
    for name, rec in EXCLUDED.items():
        rows.append({'handle': name, 'state': rec['state'], 'in_worker': False, 'in_github_lanes': False,
                     'why': rec['why'], 'measured_at': rec['measured_at'], 'measured_by': rec['measured_by'],
                     'platform': None, 'platform_note': 'excluded: not read at all',
                     'contributed_to_served_file': False})
    counts = {}
    for r in rows:
        counts[r['state']] = counts.get(r['state'], 0) + 1
    counts['contributed_to_served_file'] = sum(1 for r in rows if r.get('contributed_to_served_file'))
    return {'schema': 'telegram-channels-status/1',
            'generated_at': now,
            'rule': 'state is measured from the lanes\' own logs; gone and quiet are the two that leave the fetch '
                    'list, and they leave it in channel_merge.TG_PAUSED with the same measurement on them',
            'quiet_days': QUIET_DAYS,
            'states': list(STATES),
            'counts': counts,
            'channels': rows}


def platforms_for(handles_names, doc=None):
    """handle -> the platform label the file's alias table gives it, or None.

    Most of these channels are channels, not platforms, and None is the answer for them. It is recorded per channel
    because the platform work and this state are read together: a channel that IS a platform (an app feed named
    like «شاهد» or «StarzPlay») has to be placeable without a second table.
    """
    import importlib.util
    path = os.path.join(ROOT, 'scripts', 'build_broadcasts.py')
    spec = importlib.util.spec_from_file_location('build_broadcasts_for_status', path)
    bb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bb)
    doc = doc or (load('match_channels.json', {}) or {})
    idx = bb.build_platform_index(doc.get('platform_aliases'), doc.get('platform_aliases_exact'))
    exact = doc.get('platform_aliases_exact') or {}
    out = {}
    for handle, name_ar in handles_names.items():
        out[handle] = bb.platform_of(handle, idx, exact) or bb.platform_of(name_ar or '', idx, exact)
    return out


def channel_merge():
    """The merge module, for TG_PAUSED. One source of truth for which names are paused and why."""
    import importlib.util
    path = os.path.join(ROOT, 'scripts', 'channel_merge.py')
    spec = importlib.util.spec_from_file_location('channel_merge_for_status', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def summary(doc):
    c = doc.get('counts') or {}
    return 'telegram channels: %d listed, ' % len(doc.get('channels') or []) + ', '.join(
        '%s %d' % (k, c[k]) for k in sorted(c))


def main(argv):
    doc = build()
    print(summary(doc))
    for r in doc['channels']:
        print('  %-24s %-16s worker=%-5s gh=%-5s posts24h=%-4s last=%s rows=%s events=%s'
              % (r['handle'], r['state'], r.get('in_worker'), r.get('in_github_lanes'), r.get('posts_24h'),
                 r.get('last_post_at'), r.get('newest_channel_row_date'), r.get('goal_events_in_live_window')))
    if '--write' in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('written', os.path.relpath(OUT, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
