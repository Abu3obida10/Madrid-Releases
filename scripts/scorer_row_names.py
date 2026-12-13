"""Names on a carried row: re-resolved every run, never copied from the file that was published.

`build_league_scorers.py` carries every competition a run did not reach forward as it was published, so a partial
run cannot shrink the file. That is correct for the rows themselves and wrong for any field this build resolves
from a map: `team_ar` comes from `team_crests.json`, which gains teams between runs, so a row written before its
team was in that file kept an empty name for good - the file looked complete and nothing ever looked at it again.

The same shape has bitten this repo twice already: a value that only updates if someone remembers (the provenance
record naming an older APK than the one published, the latest-APK pointer going stale). The rule here is the fix
for it: a carried row is re-derived, not copied.
"""
import json
import os


def team_names_map(root):
    """{str(team id): Arabic name} from both maps: team_crests.json and the fotmob join beside it.

    2026-12-13 (parent): team_crests.json is keyed by ys_team_id and a scorer row carries only fotmob_team_id, so a
    team outside that map keeps an empty name even when it is in a competition the centre carries - measured on the
    served file: 15 rows in four cup competitions with no team_ar, none of their ids in the 823 teams the map holds.
    data/team_names_fotmob_ar.json is the join by fotmob id beside it, not instead of it: setdefault, so a name the
    crests map already gives always wins. Every name in that file is the owner's, given by hand.
    """
    out = {}
    try:
        for t in (json.load(open(os.path.join(root, 'team_crests.json'))) or {}).get('teams') or []:
            if t.get('ys_team_id') and t.get('name_ar'):
                out[str(t['ys_team_id'])] = t['name_ar']
    except (OSError, ValueError):
        pass
    try:
        fotmob = (json.load(open(os.path.join(root, 'data', 'team_names_fotmob_ar.json'))) or {}).get('teams') or {}
    except (OSError, ValueError):
        fotmob = {}
    for tid, name in fotmob.items():
        if tid and name:
            out.setdefault(str(tid), name)
    return out


def re_resolve_names(competitions, team_names):
    """Set team_ar on every scorer and assist row that carries a team id the map knows.

    `team_names` is the same {str(ys_team_id): name_ar} map the build uses for the rows it reads this run. A row
    whose id is not in the map is left exactly as it is: the absence is a coverage gap in the crests file, and
    blanking a name that is already there would turn a missing team into a lost name.
    """
    for competition in competitions or []:
        if not isinstance(competition, dict):
            continue
        for key in ('scorers', 'assists'):
            for row in competition.get(key) or []:
                if not isinstance(row, dict):
                    continue
                team_id = row.get('fotmob_team_id')
                if team_id is None:
                    continue
                name = (team_names or {}).get(str(team_id))
                if name:
                    row['team_ar'] = name
    return competitions
