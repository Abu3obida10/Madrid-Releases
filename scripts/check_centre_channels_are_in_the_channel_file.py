#!/usr/bin/env python3
"""Guard: a channel the centre publishes is a channel the channel file carries.

Pipeline parent 2026-12-11: 61 rows carried a channel on the card while match_channels carried no broadcast for
the same fixture. The early page lane wrote its read onto the centre and never into the file that carries
channels, so one writer published half the fact - and anything reading match_channels for a channel believed the
fixture had none. Measured on the served files at 2026-12-11T01:50Z: 60 of the 61 came from
pipeline/channel_early_reads.json, 1 was carried forward by the centre from a build whose source no longer names
it.

The identity is match_identity.identity_of, the one rule both files compute. A centre row the channel file does
not carry at all is not this guard's subject: centre_guard already prints it as `centre-only`, and no writer can
write a broadcast onto a row that does not exist.

Exit 1 with one line per row, by name; exit 0 when every published channel is in the file.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import match_identity  # noqa: E402
import channel_merge  # noqa: E402  the one fold for a channel name

CENTRE = os.path.join(ROOT, 'match_center.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')

norm = channel_merge.norm


def centre_channels(row):
    """Every channel name a centre row publishes, in the order the card prints them."""
    out = []
    for name in [row.get('channel_ar'), row.get('channel_primary'), row.get('channel_alt')] + \
            list(row.get('channel_others') or []):
        if isinstance(name, str) and name.strip() and norm(name) not in [norm(x) for x in out]:
            out.append(name.strip())
    return out


def file_channels(row):
    """Every channel name the channel file carries for the same fixture, from broadcasts and from pairs."""
    out = set()
    for key in ('broadcasts', 'pairs'):
        for entry in row.get(key) or []:
            name = (entry or {}).get('channel')
            if isinstance(name, str) and name.strip():
                out.add(norm(name))
    return out


def offenders(centre_doc, channels_doc):
    """[(identity, centre row, the names it publishes)] for every published channel the file does not back.

    The question is presence, not spelling: the channel file carries the label a source wrote and the card prints
    the registry's Arabic name for the same channel, so comparing the two names would report every row whose lane
    named its channel in English. A row the file carries with no broadcast at all is the disagreement.
    """
    chan = {}
    for row in match_identity.visible_rows(channels_doc.get('matches') or []):
        k = match_identity.identity_of(row)
        if k:
            chan.setdefault(k, row)
    out = []
    for row in centre_doc.get('matches') or []:
        names = centre_channels(row)
        if not names:
            continue
        k = match_identity.identity_of(row)
        if not k or k not in chan:
            continue          # a fixture the channel file does not carry: centre_guard's `centre-only`
        if not file_channels(chan[k]):
            out.append((k, row, names))
    return out


def carried_entries(centre_doc, channels_doc):
    """The channel-file entries that are carried rather than read, on the fixtures the centre publishes.

    Pipeline parent 2026-12-11 02:05: a carried channel is written into the file so the two files agree about the
    card, and it is listed here on every run so it stays visible. A value no source stated this build must never
    quietly become a value that was read, and a row that needs a real read is found here rather than remembered.
    """
    chan = {}
    for row in match_identity.visible_rows(channels_doc.get('matches') or []):
        k = match_identity.identity_of(row)
        if k:
            chan.setdefault(k, row)
    out = []
    for row in centre_doc.get('matches') or []:
        k = match_identity.identity_of(row)
        if not k or k not in chan:
            continue
        for entry in chan[k].get('broadcasts') or []:
            if str((entry or {}).get('source') or '') == 'carried_forward':
                out.append((k, row, entry))
    return out


def main(argv=None):
    centre = json.load(open(CENTRE, encoding='utf-8'))
    channels = json.load(open(CHANNELS, encoding='utf-8'))
    bad = offenders(centre, channels)
    held = carried_entries(centre, channels)
    print('centre rows: %d | channel rows: %d | a published channel the channel file does not carry: %d'
          % (len(centre.get('matches') or []), len(channels.get('matches') or []), len(bad)))
    for k, row, entry in held:
        print('  carried | %s | %s x %s | %s | %s'
              % (row.get('match_key'), row.get('home_ar'), row.get('away_ar'), entry.get('channel'),
                 entry.get('read_at') or 'no read time (%s)' % (entry.get('read_at_reason') or 'reason missing')))
    if held:
        print('%d carried channel(s): published from an earlier read, no source names them in this run'
              % len(held))
    for k, row, names in bad:
        print('  %s | %s | %s x %s | centre publishes %s | the channel file carries no channel for this fixture'
              % (row.get('match_key'), row.get('competition_ar'), row.get('home_ar'), row.get('away_ar'),
                 ', '.join(names)))
    if bad:
        print('FAIL     check_centre_channels_are_in_the_channel_file: %d row(s): a channel is published on a row the channel file says has none' % len(bad))
        return 1
    print('OK       check_centre_channels_are_in_the_channel_file: every published channel is in the channel file')
    return 0


if __name__ == '__main__':
    sys.exit(main())
