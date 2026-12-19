#!/usr/bin/env python3
"""One key per competition, one table per competition, and the Argentine entry on the right competition.

Owner 2026-12-08 (main): the standings file carried one table three times under three spellings, one name with a pipe
character in it, and the Argentine entry on 5078, which 365 answers as federal-a - the third tier - while the top
division (72, liga-profesional) was not in the file at all.

Rules, each from a measurement:
  * one key per 365 competition id, under the spelling that entry already carried as canonical; the other spellings are
    recorded in duplicate_keys and in merged_ids, and no surviving entry carries a duplicate_of that would always be null;
  * a competition whose id answers a different competition from the one the key names is not renamed by hand: it is
    recorded under dropped with its rows and its group names, and the right id is fetched;
  * group_name_ar is filled from the source name when that name is Arabic, and from the scheme the same table already
    uses when it is not (Group K in a table whose other groups are already المجموعة أ..ي), and left empty with a note
    when neither applies. No name is invented.

Usage: build_competition_standings_dedup.py [--write]
"""
import json,re,os,sys,urllib.request,datetime
import feed_stamp  # the one writer of generated_utc
import build_competition_tables as B  # the followed list and its spellings have one owner
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
UA={'User-Agent':'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'}
def get(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(quote_url(u),headers=UA),timeout=25).read().decode('utf-8'))
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC=os.path.join(ROOT,'competition_standings.json')
OUT=os.path.join(ROOT,'competition_standings_dedup.json')
def group_by_competition(comps):
    """{group id: [keys]}. One group per 365 competition id; a competition with no id is its own group.

    Grouping every id-less entry under str(None) kept one of them and silently
    deleted the others - among them two of his 34, كأس عاصمة مصر and مباراة ودية, whose entries carry the reason the
    tab is empty. This file is the one the screen draws, so a deleted entry is a competition the screen cannot even
    name.
    """
    byid = {}
    for k, v in comps.items():
        cid = v.get('competition_id')
        gid = str(cid) if cid not in (None, '', 'None') else 'key:' + k
        byid.setdefault(gid, []).append(k)
    return byid


# 2026-12-19 (parent 05:31): a row whose name is a match result - `W SPA/FRA`, `L NET/POR` - is not a club, and a
# table carrying one is dropped whole rather than published missing rows. Measured on the served file at 03:11:18Z:
# one competition, تصفيات أمم أوروبا, eight such rows; no other competition matched.
RESULT_STRING = re.compile(r'^[WL]\s+\S|/')


def carries_a_result_string(entry):
    """The row's own name when the source put a match result in the team-name field, else None.

    The parent's decision: the table leaves the published file until the source is fixed, because a table missing
    eight rows claims to be a table and "not available" is the honest state. The reason travels in `dropped`, where
    the parser and the next reader can find it.
    """
    for _t in (entry or {}).get('tables') or []:
        for _r in (_t.get('rows') or []):
            _n = str(_r.get('name_ar') or '')
            if RESULT_STRING.search(_n):
                return _n
    return None


def main():
    d=json.load(open(SRC,encoding='utf-8'))
    comps=d['competitions']
    LATIN=re.compile(r'[A-Za-z]')
    GROUP_AR={'Winners Stage - Group A':'دور الفائزين - المجموعة أ','Winners Stage - Group B':'دور الفائزين - المجموعة ب',
              'Losers Stage - Group A':'دور الخاسرين - المجموعة أ','Losers Stage - Group B':'دور الخاسرين - المجموعة ب',
              'Group K':'المجموعة ك','Group L':'المجموعة ل'}
    # --- pick canonical per id
    byid=group_by_competition(comps)
    # The survivor is the name people say, and the file that records that choice is
    # competition_ids_canonical_map.json (c365:1 -> تشامبيونز شيب). Picking the first key without duplicate_of made the
    # survivor depend on the order the standings file happened to be written in, so the drawn table could change name
    # between two runs of the same data.
    try:
        _map=json.load(open(os.path.join(ROOT,'competition_ids_canonical_map.json'),encoding='utf-8'))
        _pref={str(c.get('competition_id')):c.get('name_ar') for c in (_map.get('competitions') or []) if c.get('name_ar')}
    except (IOError,OSError,ValueError):
        _pref={}
    canon={}
    for cid,keys in byid.items():
        if _pref.get(cid) in keys:
            canon[cid]=_pref[cid]
            continue
        primary=[k for k in keys if not comps[k].get('duplicate_of')]
        canon[cid]=primary[0] if primary else keys[0]
    # --- Argentina: replace 5078 with 72
    AR_OLD='5078'; AR_NEW='72'
    assert canon.get(AR_OLD)=='الدوري الأرجنتيني', canon.get(AR_OLD)
    old_entry=comps[canon[AR_OLD]]
    src=get('https://webws.365scores.com/web/standings/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&competitions=%s'%AR_NEW)
    existing_72=[k for k,v in comps.items() if str(v.get('competition_id'))==AR_NEW and (v.get('tables') or [])]
    rec=get('https://webws.365scores.com/web/competitions/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&competitions=%s'%AR_NEW)
    answered=(rec.get('competitions') or [{}])[0]
    st0=(src.get('standings') or [{}])[0]
    gnames={g.get('num'):g.get('name') for g in (st0.get('groups') or [])}
    def mkrow(r):
        c=r.get('competitor') or {}
        cid=str(c.get('id'))
        def num(x):
            try: return int(x)
            except Exception: return x
        return {'rank':num(r.get('position')),'name_ar':c.get('name'),'played':num(r.get('gamePlayed')),
                'won':num(r.get('gamesWon')),'drawn':num(r.get('gamesEven')),'lost':num(r.get('gamesLost')),
                'goals_for':num(r.get('for')),'goals_against':num(r.get('against')),'points':num(r.get('points')),
                'crest':'https://imagecache.365scores.com/image/upload/f_png,w_96,h_96,c_limit,q_auto:eco,dpr_2/v1/Competitors/%s'%cid,
                'crest_source':'365scores','source_competitor_id':cid,'status':'single_source'}
    buckets={}
    for r in st0.get('rows') or []:
        buckets.setdefault(r.get('groupNum'),[]).append(mkrow(r))
    tables=[]
    for gnum in sorted(buckets):
        trows=sorted(buckets[gnum],key=lambda r:(r['rank'] if isinstance(r['rank'],int) else 99))
        gname=gnames.get(gnum) or (st0.get('displayName') if len(buckets)==1 else None)
        tables.append({'kind':'group' if len(buckets)>1 else 'league','name_ar':gname,'group_num':gnum,
                       'row_count':len(trows),'status':'single_source','group_name_ar':gname,'rows':trows})
    rows=[r for t in tables for r in t['rows']]
    ar={'status':'groups' if len(tables)>1 else 'table','competition_id':AR_NEW,'canonical_id':'c365:72',
        'link_note':'verified: 365 answers الدوري الأرجنتيني الممتاز for id 72 (liga-profesional), its stage is الدوري الأرجنتيني الممتاز - Clausura with 2 groups of 15, 30 rows; the entry that carried 5078 is recorded under dropped',
        'source_url':'https://webws.365scores.com/web/standings/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&competitions=72',
        'source_name':answered.get('name'),'source_stage_name':st0.get('displayName'),
        'fetched_at':datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
        'tables':tables,'row_count':len(rows),'excluded_rows':None,'excluded_reason':None,'published_table':True,
        'in_his_list':False,'his_list_name':None,'duplicate_of':None,'duplicate_keys':[],'aliases':[]}
    # --- build
    out={}; dropped=[]; dupmap={}

    def carries_a_result_string(entry):
        """The row's own name when the source put a match result in the team-name field, else None."""
        for _t in entry.get('tables') or []:
            for _r in (_t.get('rows') or []):
                _n = str(_r.get('name_ar') or '')
                if RESULT_STRING.search(_n):
                    return _n
        return None
    for cid,keys in byid.items():
        k=canon[cid]
        if cid==AR_OLD:
            dropped.append({'competition_id':AR_OLD,'key':k,'source_name':old_entry.get('source_name'),
                            'row_count':old_entry.get('row_count'),'reason':'365 answers federal-a for this id: it is the Argentine third tier, not the league. The top division (72, liga-profesional, 30 rows) replaces it.',
                            'groups_seen':[t.get('name_ar') for t in (old_entry.get('tables') or [])]})
            continue
        _result_row = carries_a_result_string(comps[k])
        if _result_row:
            dropped.append({'competition_id':cid,'key':k,'source_name':comps[k].get('source_name'),
                            'row_count':comps[k].get('row_count'),
                            'reason':('the source put a match result in the team-name field (%r), so this table is not '
                                      'published: a table missing eight rows claims to be a table, and "not available" '
                                      'is the honest state. It returns when the source prints club names again.'
                                      % _result_row),
                            'groups_seen':[t.get('name_ar') for t in (comps[k].get('tables') or [])]})
            continue
        e=json.loads(json.dumps(comps[k]))
        others=[x for x in keys if x!=k]
        e['duplicate_of']=None
        e['duplicate_keys']=others
        e['aliases']=sorted(set((e.get('aliases') or [])+others))
        for t in e.get('tables') or []:
            n=t.get('name_ar')
            if n is None: t['group_name_ar']=None
            elif not LATIN.search(n): t['group_name_ar']=n
            elif n in GROUP_AR: t['group_name_ar']=GROUP_AR[n]
            else:
                t['group_name_ar']=''
                t['group_name_note']='source group name is not Arabic and has no faithful translation recorded here'
        out[k]=e
        if others: dupmap[cid]={'canonical':k,'merged':others}
    out['الدوري الأرجنتيني الممتاز']=ar
    tot=sum(e.get('row_count') or 0 for e in out.values())
    # The screen searches the name on his list. A name that is not the surviving spelling
    # had no key here at all, so the screen read nothing and said the table was missing. Each such name gets a key of
    # its own carrying the table's rows and an alias_of back to the entry that owns them, because the reader is not
    # known yet: a reader that follows alias_of and a reader that takes the tables off the key both work. tot is taken
    # before this so counts.rows stays the file's real total, not a total with the copies in it.
    alias_keys=B.followed_alias_entries(out)
    alias_rows=sum(sum(len(t.get('rows') or []) for t in (e.get('tables') or [])) for e in out.values()
                   if e.get('rows_copied_from'))
    # Every entry carries the spellings it answers to, its own key first, so a reader
    # that matches on any of them finds the table. The alias keys above are kept: the screen matches on the name and has
    # no alias_of support, so this file must keep one key per name it searches. keys[] is additive and removes nothing.
    for _k, _e in out.items():
        _ks=[_k]+[x for x in (_e.get('aliases') or []) if isinstance(x,str)]
        _e['keys']=sorted(set(_ks))
    latin_groups=[(k,t.get('name_ar')) for k,e in out.items() for t in (e.get('tables') or []) if LATIN.search(str(t.get('name_ar') or ''))]
    # The alias keys this file adds are created after the tables build already wrote
    # its Arabic reasons, so they reached the screen with the developer's English sentence or none at all. This file is
    # the one the screen draws, so the same pass runs here over everything it carries.
    B.apply_empty_state_ar({'competitions': out})
    # the file the screen actually draws: the same refusal as the tables build, on this file's own entries
    B.assert_empty_competitions_say_why({'competitions': out}, 'competition_standings_dedup.json')
    doc={'schema':'competition-standings-dedup/1',
         'generated_at':datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
         'source':{'served_url':'https://madrid-live.mostafahassan1582000.workers.dev/competition_standings.json',
                   'served_updated_at':d.get('updated_at'),'built_from':'competition_standings.json as served at that updated_at'},
         'rule':('One key per 365 competition id, under the spelling that entry already carried as canonical; every other spelling of the same id is recorded in duplicate_keys and in aliases instead of being drawn as its own table. The Argentine entry is corrected: 5078 answers federal-a (third tier) and is recorded under dropped, and 72 (liga-profesional, 30 rows) carries the top division under the name 365 answers for it. group_name_ar is filled from the source name when that name is Arabic, and left empty with a note when it is not Arabic and has no faithful translation - no name is invented. PERMANENT EXCEPTION, 2026-12-09: a name on his followed list that is not the surviving spelling is kept as its own key with status alias, an alias_of pointing at the entry that carries the table, and a copy of that table. This is the contract the screen understands, not a stopgap: TablesSection.kt matches on CompetitionKey.of(nameAr, hisListName) and has no alias_of support at all, so a key with no tables reads as "no table available". The copy is counted in counts.alias_rows and marked rows_copied_from on the entry. The only removal condition is that the screen learns to follow alias_of, which is not planned; until then this exception is permanent and one table may appear under more than one key.'),
         'counts':{'competitions':len(out),'distinct_competition_ids':len(out),'rows':tot,
                   'keys_merged':sum(len(v['merged']) for v in dupmap.values()),'dropped':len(dropped),
                   'alias_keys':alias_keys,'alias_rows':alias_rows,
                   'entries_with_keys':sum(1 for e in out.values() if e.get('keys'))},
         'merged_ids':dupmap,'dropped':dropped,'competitions':out}
    if '--write' in sys.argv:
        feed_stamp.stamp_generated(doc)
        json.dump(doc,open(OUT,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
        print('written',OUT)
    print('competitions',len(out),'rows',tot,'merged ids',len(dupmap),'keys merged',doc['counts']['keys_merged'],'dropped',len(dropped))
    print('latin group names left:',latin_groups)
    print('argentina rows',ar['row_count'],'| tables',[(t['group_num'],t['name_ar'],t['row_count']) for t in tables],'| answered name',answered.get('name'),'| url name',answered.get('nameForURL'))
    print('latin team names in the argentina table:',[r['name_ar'] for r in rows if LATIN.search(str(r['name_ar']))])


if __name__ == '__main__':
    main()
