#!/usr/bin/env python3
"""A field dropped under a rule the owner cancelled is read back, not deleted.

Owner 2026-12-18 (parent 15:48 Cairo): «حذف السجل مش إصلاح. السجل `colour_dropped` معناه إن اللون اتشال. لو شيلنا
السجل، اللون مش هيرجع — هيبقى متشال من غير سبب مكتوب. فالصح: السجل ده بيتقرا، والقيمة بتترجع. ولو مش قادر يرجّع،
يكتب `reason: policy_changed_source_allowed` + `restore: failed`. مش يتمسح.»

The rule this undoes: `publish_guard.BANNED_HOSTS` is `()` - the owner's decision of 2026-12-13 - so nothing is
forbidden. The drop pass in `build_match_details_feed.py` only fires when a host is forbidden, so it writes nothing
new; what it wrote before the policy settled is still in the served tree. Measured on `origin/main` at 00e51a0 across
1,375 documents: **474** `<field>_dropped` records say `reason: banned_domain` (243 documents, in `teams.home`,
`teams.away`, `coaches.home`, `coaches.away`), and **162** more say no reason at all.

Both shapes are restorable from what the record already carries, with no network read:

  * `colour_dropped` - the team id is in `provenance.source_url` (`https://www.fotmob.com/teams/867280/overview`) and
    the colour is in `club_profile/index.json` under that id, which is the file the record names as `named_by`. A
    document that has the colour present carries `"colour": "#101010"` from exactly that file.
  * `photo_dropped` - the record kept `ref`, the path with the host cut off (`/image_resources/playerimages/…png`),
    and a document that has the photo present carries `https://images.fotmob.com` + that path.

A record that cannot be restored keeps its place and says why: `reason: policy_changed_source_allowed`,
`restore: failed`, and a sentence naming what was missing. A record with no reason at all gets `reason: unrecorded`
first, so no row ever says "this was dropped" without saying why - the parent's second instruction.
"""
import json
import os
import re

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PHOTO_BASE = 'https://images.fotmob.com'
REASON_A_CANCELLED_RULE = 'policy_changed_source_allowed'
REASON_NOT_RECORDED = 'unrecorded'
TEAM_ID = re.compile(r'/teams/(\d+)/')


def profiles(path=None):
    """{team_id: colour} from the club profile index, the file the drop record names as its source."""
    path = path or os.path.join(ROOT, 'club_profile', 'index.json')
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    teams = doc.get('teams') or {}
    return {str(k): (v or {}).get('colour') for k, v in teams.items() if isinstance(v, dict)}


def _colour_for(record, colours, block=None):
    url = ((record.get('provenance') or {}).get('source_url') or '')
    m = TEAM_ID.search(url)
    if not m and isinstance(block, dict):
        # the record itself names no page in 42 of the 474: the block it sits in carries the same team page on its
        # own provenance, written by the same read, so the id is there even when the record dropped it
        for rec in (block.get('provenance') or {}).values():
            if isinstance(rec, dict):
                m = TEAM_ID.search(rec.get('source_url') or '')
                if m:
                    break
    if not m:
        return None, 'the record names no team page, so the team id it came from is not in it'
    colour = colours.get(m.group(1))
    if not isinstance(colour, str) or not colour.strip():
        return None, 'club_profile/index.json carries no colour for team %s' % m.group(1)
    return colour, None


def _photo_for(record):
    ref = record.get('ref')
    if not isinstance(ref, str) or not ref.startswith('/'):
        return None, 'the record kept no path for the photo, so there is nothing to put back'
    return PHOTO_BASE + ref, None


def restore(doc, colours=None):
    """Put back every value a cancelled rule dropped. Returns the counts this document answers with.

    A record that is put back is removed with the field it described: the field is there, so a record saying it was
    removed would be the same contradiction the other way round. A record that cannot be put back stays and says so.
    """
    colours = profiles() if colours is None else colours
    out = {'colour': 0, 'photo': 0, 'failed': 0, 'unrecorded': 0, 'already_failed': 0}

    def walk(node):
        if isinstance(node, dict):
            for key in [k for k in list(node.keys()) if k.endswith('_dropped')]:
                record = node.get(key)
                if not isinstance(record, dict) or not record.get('dropped'):
                    continue
                field = key[:-len('_dropped')]
                if record.get('restore') == 'failed' and record.get('reason') == REASON_A_CANCELLED_RULE:
                    # already measured and already saying why: retrying it every cycle would rewrite the document
                    # every cycle without changing a byte of what it says
                    out['already_failed'] += 1
                    continue
                if not record.get('reason'):
                    record['reason'] = REASON_NOT_RECORDED
                    out['unrecorded'] += 1
                if field == 'colour':
                    value, why = _colour_for(record, colours, node)
                elif field == 'photo':
                    value, why = _photo_for(record)
                else:
                    value, why = None, 'no rule in this pass knows how to put %r back' % field
                if value is None:
                    record['reason'] = REASON_A_CANCELLED_RULE
                    record['restore'] = 'failed'
                    record['restore_note'] = why
                    out['failed'] += 1
                    continue
                node[field] = value
                node.pop(key, None)
                out[field] = out.get(field, 0) + 1
            for value in list(node.values()):
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return out
