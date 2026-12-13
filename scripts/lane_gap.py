"""Does the lane it just published still owe a read? Exit 0 when it does, 1 when it does not.

Owner 2026-12-13 (parent): the fallback reader ran only when the worker lane was unreadable (rc 3). Measured that
evening, the lane was readable and still four in-play rows sat 6 to 27 minutes old while the file said `live` - so
"the lane answered" was taken as "the lane is keeping up", and the second reader on a second egress stayed idle
while the first one fell behind. A lane that answers and cannot keep its own in-play rows inside the gate has a gap,
and the gap is what the second reader is for.

The gate is the app's own number (lane_blocked.GATE_S), not a second one chosen here.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_blocked  # noqa: E402


def needs_fallback(doc, now=None, gate=lane_blocked.GATE_S):
    """(True, why) when the published lane owes a read, (False, why) when it does not."""
    if not isinstance(doc, dict):
        return True, 'no readable lane document'
    gap = lane_blocked.rows_past_the_gate(doc.get('matches'), now=now, gate=gate)
    if gap['past_gate']:
        return True, '%d of %d in-play row(s) past the %d s gate' % (gap['past_gate'], gap['in_play'], gate)
    if not gap['in_play']:
        return False, 'no in-play row to keep fresh'
    return False, '%d in-play row(s), all inside the %d s gate' % (gap['in_play'], gate)


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    argv = argv or sys.argv[1:]
    if argv and argv[0] == '--root':
        root = argv[1]
    try:
        doc = json.load(open(os.path.join(root, 'live_ticks.json'), encoding='utf-8'))
    except Exception as e:  # noqa: BLE001 - an unreadable file is a gap, not a pass
        print('lane gap: live_ticks.json unreadable (%s) - a read is owed' % e)
        return 0
    owed, why = needs_fallback(doc)
    print('lane gap: %s (%s)' % ('a read is owed' if owed else 'nothing owed', why))
    return 0 if owed else 1


if __name__ == '__main__':
    sys.exit(main())
