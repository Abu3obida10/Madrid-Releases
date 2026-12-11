# Capturing the satellite layer

The layer is a **dated snapshot**, not a live feed. Every row in `sat_frequencies.json` carries the page it came from
and the date it was read, so a stale row is visible instead of silent.

## Why it cannot run on a cron

`en.kingofsat.net` answers **403** to every plain fetch (curl, the web fetcher). The captures below were taken in a
real browser session. A headless CI job hits the same wall. So the refresh is a deliberate, repeatable browser run,
not a scheduled one.

`sat_feeds.json` is different: `live-feed.net/tv-guide` answers a plain GET, and `scripts/sat_feeds.py` refreshes it
on the existing workflow. That file is not touched by this procedure.

## Taking a capture (about 10 minutes for 15 positions)

1. Open a browser session and go to `https://en.kingofsat.net/pos-<POSITION>` for each position, e.g. `pos-7W`,
   `pos-8W`, `pos-26E`, `pos-13E`, `pos-16E`, `pos-19.2E`, `pos-0.8W`, `pos-23.5E`, `pos-28.2E`, `pos-42E`,
   `pos-36E`, `pos-30W`, `pos-7E`, `pos-25.5E`.
   The path has no `.php` suffix; `pos-7W.php` returns "Page not found".
2. On each page run this extraction (it returns every transponder that carries at least one sport channel, plus any
   transponder that carries a channel the published map already knows, with its channels):

```js
// CARRY: every channel name in the current channel_sat_map.json, normalised (lowercase, no trailing "hd").
// Without it a channel KingOfSat files under Entertainment (MBC Action) disappears from the map on the next refresh.
const CARRY=new Set([...]);
const norm=s=>(s||'').normalize('NFKC').toLowerCase().replace(/\s+hd$/,'').replace(/\s+/g,' ').trim();
const SP=/sport|thmanyah|mbc|bein|ssc|dubai|abu dhabi|ad sport|ahly|ahli|nile|kass|arena|canal\+|eleven|dazn|sky sport|nova sport|polsat sport|bt sport|tnt sport|espn|fox sport|alhayat|match!/i;
const heads=[...document.querySelectorAll('table.kos-frequency-header')];
const out=[];
for(const h of heads){
  const txt=h.innerText.replace(/\s+/g,' ').trim();
  let e=h.nextElementSibling, det=null;
  while(e && !(e.tagName==='TABLE' && e.classList.contains('kos-frequency-header'))){
    if(e.classList && e.classList.contains('frequency-details')) det=e;
    e=e.nextElementSibling;
  }
  if(!det) continue;
  const rows=[...det.querySelectorAll('tr')].slice(1).map(r=>[...r.querySelectorAll('td')].map(x=>x.innerText.replace(/\s+/g,' ').trim()));
  const hits=rows.filter(r=>(r[3]||'').match(/sport/i)||SP.test(r[1]||'')||CARRY.has(norm(r[1])));
  if(hits.length) out.push({hdr:txt,ch:hits.map(r=>({n:r[1],c:r[2],cat:r[3],pkg:r[4],enc:r[5],sid:r[6]}))});
}
return JSON.stringify({n:out.length,out});
```

3. Also capture the satellite table of the same page (names, NORAD ids, channel and frequency counts):

```js
const tbs=[...document.querySelectorAll('table')]; let res=[];
for(const t of tbs){ if(/Orbital position/i.test(t.innerText.slice(0,200))){
  res=[...t.querySelectorAll('tr')].slice(1).map(r=>[...r.querySelectorAll('td,th')].map(c=>c.innerText.replace(/\s+/g,' ').trim())); break; } }
return JSON.stringify(res);
```

4. Write `sat_raw/<POSITION>.json`:

```json
{"position": "7W", "source_url": "https://en.kingofsat.net/pos-7W", "fetched_at": "YYYY-MM-DDTHH:MM:SSZ",
 "satellites": [{"position": "7.0°W", "name": "Nilesat 301", "norad": "52817", "channels": "102", "frequencies": "71", "longitude": "6.98°W", "updated": "2026-11-16 22:53"}],
 "transponders": [{"hdr": "7.0°W Nilesat 301 5 11746.50 V ... DVB-S QPSK 27500 5/6 2026-12-05", "ch": [{"n": "...", "c": "...", "cat": "Sport", "pkg": "...", "enc": "Clear", "sid": "..."}]}]}
```

`fetched_at` is the only date the builder trusts for `verified_at`; put the real capture time in it.

## Rebuilding

```bash
python3 scripts/build_sat_data.py            # satellites.json, sat_frequencies.json, channel_sat_map.json
python3 scripts/build_match_sat_verified.py  # channel_alias_ar.json, match_satellite_verified.json
python3 scripts/make_state.py
python3 -m unittest discover -s tests -p "test_sat_data.py"
scripts/publish.sh "sat: refresh captures"
```

`build_sat_data.py --check` exits 1 if a written file would change, so CI can tell a stale layer from a fresh one.

## Rules the builder enforces

- A frequency is written only from a capture; a field the capture does not state stays `null`.
- A transponder belongs to the satellite the capture names, never to the position label (7W holds Nilesat 201/301 and
  Eutelsat 7 West A; 26E holds Badr 8 and Es'hail 2).
- `scripts/sat_feeds.py` corrects a row's position only inside a slot cluster (7W↔8W, 26E↔25.5E) and only when the
  verified layer has that frequency and polarity on the neighbour. A frequency that also exists on an unrelated
  satellite is never used to move a row: an early version of that rule produced 267 wrong moves and was reverted.
- Match rows carry only the slots the audience receives (7W, 8W, 26E). A MENA channel's French or Turkish feed sits
  elsewhere and is never offered.
