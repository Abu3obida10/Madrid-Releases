/**
 * madrid-control — the subtitle Worker for the Arda TV launcher.
 *
 * Deployed at https://madrid-control.mostafahassan1582000.workers.dev and called by the
 * launcher through /subs/search, /subs/download and /subs/sd; /subs/stats is for
 * diagnostics. This file is the deployed source: upload it to the Worker named
 * madrid-control (module syntax, main module worker.js, compatibility date 2026-12-04).
 *
 * Secrets live in Cloudflare, never in this file:
 *   OPENSUBTITLES_KEY  OpenSubtitles API key (consumer "ArdaTVAndroid")
 *   SUBDL_KEY          SubDL API key (free plan: 2,000 requests/day, 50 downloads/day)
 *   ADMIN_TOKEN        guards /reports, /admin/config and /subs/stats
 * Binding: KV, holding the runtime config, the diagnostics counters and the last
 * subtitle query a device asked for.
 *
 * Behaviour: OpenSubtitles answers first. SubDL answers when OpenSubtitles errors or has
 * no Arabic row for the title, and when it refuses a download (401/403/406/429). Every
 * subtitle response carries "source" so diagnostics can say which one served it.
 */
const VER="1.2.0",CFG={config_version:1,screens:{live:true,fixtures:true,alerts:true,lineups:true,standings:true,news:true},flags:{alerts_ntfy:true,alerts_file_fallback:true,verbose_logging:false},refresh_seconds:{live:30,fixtures:300,alerts:60,lineups:120,config:900},data_base:"https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/",data_files:{alerts:"match_alerts.json",favorites:"favorites_fixtures.json",live:"match_live.json",state:"state.json",cycle_stamp:"cycle_stamp.json"}};const JR=(o,s)=>new Response(JSON.stringify(o),{status:s||200,headers:{"content-type":"application/json","cache-control":"no-store","access-control-allow-origin":"*"}});const AUTH=(q,e)=>!!e.ADMIN_TOKEN&&q.headers.get("authorization")=="Bearer "+e.ADMIN_TOKEN;const BUF=new Map();async function flush(e,k,m){try{const cur=(await e.KV.get(k,"json"))||{kind:m.kind,device:m.device,events:[]};cur.events=cur.events.concat(m.ev).slice(-1000);await e.KV.put(k,JSON.stringify(cur),{expirationTtl:604800});BUF.delete(k)}catch(x){}}export default{async fetch(q,e,x){const u=new URL(q.url),p=u.pathname;if(p=="/config"){let o=null;try{o=e.KV?await e.KV.get("cfg","json"):null}catch(z){}return JR(o?Object.assign({},CFG,o):CFG)}if(p=="/report"&&q.method=="POST"){let body={};try{body=await q.json()}catch(z){return JR({ok:true,ignored:1})}const kind=String(body.kind||"").replace(/[^\w-]/g,"").slice(0,20),dev=String(body.device||"").replace(/[^\w.-]/g,"").slice(0,40),now=Date.now(),at=new Date(now).toISOString();let ev=Array.isArray(body.events)?body.events.slice(0,100):[];if(!kind||!dev||!ev.length||!e.KV)return JR({ok:true,ignored:1});ev=ev.map(v=>(v&&typeof v=="object")?Object.assign({_at:at},v):{_at:at,v:String(v).slice(0,200)});const k="d:"+kind+":"+dev+":"+at.slice(0,10);let m=BUF.get(k);if(!m){m={kind:kind,device:dev,ev:[],first:now};BUF.set(k,m)}m.ev=m.ev.concat(ev);if(now-m.first>=300000||m.ev.length>=100)x.waitUntil(flush(e,k,m));return JR({ok:true})}if(p=="/reports"){if(!AUTH(q,e))return JR({ok:false},401);const kd=u.searchParams.get("kind")||"",dv=u.searchParams.get("device")||"",lm=Math.min(+u.searchParams.get("limit")||100,500);const l=await e.KV.list({prefix:"d:"+(kd?kd+":":""),limit:200});let out=[];for(const n of l.keys){const t=n.name.split(":");if(dv&&t[2]!=dv)continue;const cur=await e.KV.get(n.name,"json");if(cur)for(const v of cur.events.slice().reverse())out.push(Object.assign({kind:t[1],device:t[2]},v))}out.sort((s1,s2)=>String(s2._at).localeCompare(String(s1._at)));return JR({ok:true,count:out.length,events:out.slice(0,lm),note:"newest first; events still buffered in the worker (up to 5 min) are not included"})}if(p=="/admin/config"&&q.method=="POST"){if(!AUTH(q,e))return JR({ok:false},401);let body;try{body=await q.json()}catch(z){return JR({ok:false},400)}body.config_version=(CFG.config_version+Date.now()/1000|0);await e.KV.put("cfg",JSON.stringify(body));return JR({ok:true,config_version:body.config_version})}if(p=="/"||p=="/health"||p=="/version")return JR({ok:true,service:"madrid-control",version:VER,config_version:CFG.config_version,storage:!!e.KV,subdl:!!e.SUBDL_KEY,time:new Date().toISOString()});
    // ---- Subtitles: OpenSubtitles primary, SubDL fallback (2026-12-11) ----
    // OpenSubtitles is the source for everything it has in Arabic. SubDL answers only
    // when OpenSubtitles fails, refuses the download, or has no Arabic row for the
    // title - and every response says which one served it, so diagnostics can tell.
    const SUA="ArdaTV/1.0 (Android TV)";
    const SD_BASE="https://api.subdl.com/api/v1/subtitles", SD_DL="https://dl.subdl.com";
    // A SubDL subtitle is identified by the two numbers in its /subtitle/<x>-<y>.zip
    // path. They are carried to the app inside the numeric file_id, offset far above
    // any OpenSubtitles id, so the app's contract does not change and the Worker needs
    // no lookup table to answer the download.
    const SD_OFF=4000000000000000, SD_SPAN=10000000;
    const sdEnabled=!!e.SUBDL_KEY;
    function passthru(u,ps){ for(const k of ["year","season_number","episode_number","type","imdb_id"]){ const v=u.searchParams.get(k); if(v) ps.set(k,v); } }
    async function osSearch(u,q,langs){
      const ps=new URLSearchParams(); ps.set("query",q); ps.set("languages",langs);
      ps.set("order_by","download_count"); ps.set("order_direction","desc");
      passthru(u,ps);
      let r; try{ r=await fetch("https://api.opensubtitles.com/api/v1/subtitles?"+ps.toString(),{headers:{"Api-Key":e.OPENSUBTITLES_KEY,"User-Agent":SUA,"Accept":"application/json"}}); }catch(z){ return {ok:false,error:"upstream_unreachable"}; }
      if(!r.ok) return {ok:false,error:"opensubtitles_error",status:r.status};
      let d={}; try{ d=await r.json(); }catch(z){ return {ok:false,error:"opensubtitles_bad_json"}; }
      const items=(d.data||[]).map(x=>{ const a=x.attributes||{}, f=a.files||[], fd=a.feature_details||{}; return {file_id:f[0]&&f[0].file_id,language:a.language,release:a.release,downloads:a.download_count,ratings:a.ratings,movie:fd.movie_name,year:fd.year,season:fd.season_number,episode:fd.episode_number,hearing_impaired:a.hearing_impaired,format:a.format,source:"opensubtitles"}; });
      return {ok:true,total:d.total_count||items.length,items:items};
    }
    function sdDecode(fid){ const n=fid-SD_OFF; if(!(n>0)) return null; const x=Math.floor(n/SD_SPAN), y=n%SD_SPAN; if(!(x>0)) return null; return {x:x,y:y}; }
    function sdPayload(u,fid,extra){
      const p=sdDecode(fid); if(!p) return {ok:false,error:"bad_subdl_id"};
      return Object.assign({ok:true,link:u.origin+"/subs/sd?x="+p.x+"&y="+p.y,file_name:"subdl-"+p.x+"-"+p.y+".zip",source:"subdl"},extra||{});
    }
    async function sdSearch(u,q,langs){
      const ps=new URLSearchParams(); ps.set("api_key",e.SUBDL_KEY||"");
      // SubDL matches a title, not a release line: a trailing year belongs in its own
      // parameter, and left in the name it finds nothing at all.
      const raw=String(q).trim();
      const ep=/^(.*?)[\s._-]*[Ss](\d{1,2})[Ee](\d{1,3})$/.exec(raw);
      const my=/^(.*?)[\s._-]*\(?((?:19|20)\d{2})\)?$/.exec(raw);
      ps.set("film_name",ep?ep[1].trim():((my&&my[1])||raw).trim());
      ps.set("languages",String(langs||"ar").toUpperCase()); ps.set("subs_per_page","30");
      if(ep){ ps.set("type","tv"); ps.set("season_number",String(+ep[2])); ps.set("episode_number",String(+ep[3])); }
      passthru(u,ps);
      if(my&&!ep&&my[2]&&!ps.get("year")) ps.set("year",my[2]);
      let r; try{ r=await fetch(SD_BASE+"?"+ps.toString(),{headers:{"User-Agent":SUA,"Accept":"application/json"}}); }catch(z){ return {ok:false,error:"subdl_unreachable"}; }
      if(!r.ok) return {ok:false,error:"subdl_error",status:r.status};
      let d={}; try{ d=await r.json(); }catch(z){ return {ok:false,error:"subdl_bad_json"}; }
      if(d.status===false) return {ok:false,error:d.error||"subdl_error"};
      const r0=(d.results||[])[0]||{}; const items=[];
      for(const s of (d.subtitles||[])){
        const m=/\/subtitle\/(\d{1,7})-(\d{1,7})\.zip/.exec(s.url||""); if(!m) continue;
        items.push({file_id:SD_OFF+(+m[1])*SD_SPAN+(+m[2]),language:String(s.language||langs||"ar").toLowerCase(),release:s.release_name||s.name,movie:r0.name,year:r0.year,downloads:s.download_count||0,ratings:0,season:s.season,episode:s.episode,hearing_impaired:!!s.hi,format:s.format,source:"subdl"});
      }
      return {ok:true,total:items.length,items:items};
    }
    function bump(k){ return e.KV?e.KV.get(k).then(v=>e.KV.put(k,String((+v||0)+1))).catch(()=>{}):Promise.resolve(); }
    if(p=="/subs/search"){
      const q=u.searchParams.get("q")||""; if(!q) return JR({ok:false,error:"q is required"},400);
      const langs=u.searchParams.get("langs")||"ar";
      // Remember the title this device is looking at: it is what lets a download that
      // OpenSubtitles refuses be answered by SubDL without the app changing.
      if(e.KV) x.waitUntil(e.KV.put("subs:lastq",JSON.stringify({q:q,langs:langs,ts:Date.now()}),{expirationTtl:3600}).catch(()=>{}));
      const r=await osSearch(u,q,langs);
      if(!r.ok||!(r.items||[]).length){
        const reason=r.ok?"opensubtitles_empty":(r.error||"opensubtitles_error");
        if(sdEnabled){ const s=await sdSearch(u,q,langs); if(s.ok&&(s.items||[]).length) return JR({ok:true,total:s.total,items:s.items,source:"subdl",fallback_from:reason}); }
        if(r.ok) return JR({ok:true,total:0,items:[],source:"opensubtitles"});
        return JR({ok:false,error:r.error||"opensubtitles_error",status:r.status},502);
      }
      return JR({ok:true,total:r.total,items:r.items,source:"opensubtitles"});
    }
    if(p=="/subs/download"){
      const fid=Number(u.searchParams.get("file_id")||0); if(!fid) return JR({ok:false,error:"file_id is required"},400);
      if(fid>=SD_OFF){ if(!sdEnabled) return JR({ok:false,error:"subdl_not_configured"},503); const pay=sdPayload(u,fid); if(e.KV) x.waitUntil(bump("subs:src:subdl")); return JR(pay); }
      let r=null; try{ r=await fetch("https://api.opensubtitles.com/api/v1/download",{method:"POST",headers:{"Api-Key":e.OPENSUBTITLES_KEY,"User-Agent":SUA,"Accept":"application/json","Content-Type":"application/json"},body:JSON.stringify({file_id:fid})}); }catch(z){ r=null; }
      let d={}; if(r){ try{ d=await r.json(); }catch(z){} }
      if(r&&r.ok){ if(e.KV) x.waitUntil(bump("subs:src:opensubtitles")); return JR({ok:true,link:d.link,file_name:d.file_name,remaining:d.remaining,requests:d.requests,source:"opensubtitles"}); }
      const status=r?r.status:0;
      const refused=(!r||status===401||status===403||status===406||status===429);
      if(sdEnabled&&refused&&e.KV){
        try{
          const lq=await e.KV.get("subs:lastq","json");
          if(lq&&lq.q&&Date.now()-(lq.ts||0)<900000){
            const alt=await sdSearch(u,lq.q,lq.langs||"ar");
            if(alt.ok&&(alt.items||[]).length){
              const pay=sdPayload(u,alt.items[0].file_id,{fallback_from:"opensubtitles",fallback_status:status,opensubtitles_error:d.message||"download_refused"});
              x.waitUntil(bump("subs:src:subdl"));
              return JR(pay);
            }
          }
        }catch(z){}
      }
      return JR({ok:false,error:d.message||"download_failed",status:status,remaining:d.remaining,source:"opensubtitles"},status===429?429:502);
    }
    if(p=="/subs/sd"){
      // The SubDL file, streamed through here so the API key never reaches the app.
      const xq=String(u.searchParams.get("x")||""), yq=String(u.searchParams.get("y")||"");
      if(!/^\d{1,8}$/.test(xq)||!/^\d{1,8}$/.test(yq)||!sdEnabled) return JR({ok:false,error:"bad_request"},400);
      let r; try{ r=await fetch(SD_DL+"/subtitle/"+xq+"-"+yq+".zip?api_key="+e.SUBDL_KEY,{headers:{"User-Agent":SUA}}); }catch(z){ return JR({ok:false,error:"subdl_unreachable"},502); }
      if(!r.ok) return JR({ok:false,error:"subdl_download_failed",status:r.status},502);
      return new Response(r.body,{headers:{"content-type":"application/zip","cache-control":"no-store","access-control-allow-origin":"*"}});
    }
    if(p=="/subs/stats"){
      if(!AUTH(q,e)) return JR({ok:false},401);
      const os=await (e.KV?e.KV.get("subs:src:opensubtitles"):null), sd=await (e.KV?e.KV.get("subs:src:subdl"):null);
      return JR({ok:true,subdl_configured:sdEnabled,downloads:{opensubtitles:+(os||0),subdl:+(sd||0)},last_query:await (e.KV?e.KV.get("subs:lastq","json"):null)});
    }
    return JR({ok:false},404)}};
