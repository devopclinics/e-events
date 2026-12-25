import {useEffect,useRef,useState} from 'react'
import QrCameraScanner from './QrCameraScanner'
import {phoneQuery} from '../utils/contactSearch.mjs'
import {juniorCan} from '../utils/juniorPermissions'
import {QUICK_STATIONS,quickStationAvailable,defaultQuickStation} from '../utils/juniorQuickCheckin.mjs'
import './JuniorQuickCheckin.css'

export function JuniorQuickCheckinSetting({config,call,reload,busy}){
 const [saving,setSaving]=useState(false),[error,setError]=useState('')
 async function toggle(){if(busy||saving||config.read_only)return;setSaving(true);setError('');try{await call('/quick-checkin','PUT',{enabled:!config.quick_checkin_enabled,expected_enabled:!!config.quick_checkin_enabled});await reload()}catch(e){setError(e.message)}finally{setSaving(false)}}
 return <section className="jp-quick-setting" aria-label="Optional quick check-in settings"><h3>Optional quick check-in</h3><p>Offer a second, compact process for arrival, daily drop-off, classroom handovers, movements and pickup. The standard process remains available and opens by default. Staff choose a station and can switch back at any time.</p><button type="button" role="switch" aria-checked={!!config.quick_checkin_enabled} disabled={busy||saving||config.read_only} onClick={toggle}>{saving?'Saving…':config.quick_checkin_enabled?'Turn off optional quick check-in':'Enable optional quick check-in'}</button><p>{config.quick_checkin_enabled?'Available as an optional choice.':'Off for this event.'} This setting does not record attendance, move children or send messages.</p>{error&&<p role="alert" className="jp-error">{error}</p>}</section>
}

export default function JuniorQuickCheckin({config,children,call,busy,onOpen,onStandard,onFamily,onTeam}){
 const stations=QUICK_STATIONS.filter(([key])=>quickStationAvailable(key,config))
 const [station,setStation]=useState(()=>defaultQuickStation(config)),[query,setQuery]=useState(''),[camera,setCamera]=useState(false),[error,setError]=useState(''),[looking,setLooking]=useState(false),[matches,setMatches]=useState(null)
 const generation=useRef(0),mounted=useRef(true),input=useRef(null),scanBusy=useRef(false)
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;generation.current++}},[])
 const selected=stations.some(([id])=>id===station)?station:defaultQuickStation(config)
 function reset(value){generation.current++;setQuery(value);setMatches(null);setError('');setLooking(false)}
 async function find(e){e.preventDefault();const value=query.trim();if(value.length<2||looking||busy)return;const ticket=++generation.current;setLooking(true);setError('');setMatches(null)
  try{
   // Exact QR / participant-ID resolution first; names and phones are never guessed.
   let found=null
   try{found=await call('/resolve','POST',{token:value})}catch(e){if(![400,404,422].includes(e.status))throw e}
   if(!mounted.current||ticket!==generation.current)return
   if(found?.child_id){await onOpen(found.child_id,selected);return}
   const digits=phoneQuery(value),canFindPhone=['checkin','children','messages'].some(p=>juniorCan(config,p))
   let rows
   if(digits&&canFindPhone)rows=await call('/children?guardian_phone='+encodeURIComponent(digits))
   else{const term=value.toLocaleLowerCase();rows=children.filter(c=>(c.name||'').toLocaleLowerCase().includes(term)||(c.reference||'').toLocaleLowerCase()===term)}
   if(mounted.current&&ticket===generation.current)setMatches(rows)
  }catch(e){if(mounted.current&&ticket===generation.current)setError(e.message)}finally{if(mounted.current&&ticket===generation.current)setLooking(false)}
 }
 async function scan(raw){if(scanBusy.current||busy)return;scanBusy.current=true;const ticket=++generation.current;setCamera(false);setLooking(true);setError('');try{const found=await call('/resolve','POST',{token:raw});if(mounted.current&&ticket===generation.current)await onOpen(found.child_id,selected)}catch(e){if(mounted.current&&ticket===generation.current)setError(e.message)}finally{scanBusy.current=false;if(mounted.current&&ticket===generation.current)setLooking(false)}}
 return <section className="jp-panel jp-quick" aria-label="Optional quick check-in"><header className="jp-quick-header"><div><span className="jp-eyebrow">Optional second process</span><h2>Quick check-in</h2><p>Scan or find the person in front of you. Review and confirm the next handover.</p></div><button type="button" disabled={busy||looking} onClick={onStandard}>Use standard process</button></header><div className="jp-quick-station"><label>My station<select aria-label="Quick check-in station" value={selected} disabled={busy||looking} onChange={e=>{setStation(e.target.value);reset('');setCamera(false)}}>{stations.map(([id,title])=><option key={id} value={id}>{title}</option>)}</select></label><small>Classroom receipt is selected by default. Switch stations for arrival, movements or pickup. Scanning only opens the record; it never records a handover.</small></div><button type="button" className="jp-primary" disabled={busy||looking} onClick={()=>{setCamera(v=>!v);setError('')}}>{camera?'Close camera':'Scan participant / JP badge'}</button>{camera&&<QrCameraScanner responsive disabled={busy||looking} onScan={scan}/>}<form className="jp-quick-find" onSubmit={find}><label>Participant ID, child’s name{['checkin','children','messages'].some(p=>juniorCan(config,p))?' or guardian phone':''}<input ref={input} aria-label="Quick find child" type="search" value={query} autoComplete="off" minLength={2} maxLength={255} required placeholder="e.g. ME-4677" disabled={busy||looking} onChange={e=>reset(e.target.value)}/></label><button disabled={busy||looking||query.trim().length<2}>{looking?'Finding…':'Find child'}</button></form>{error&&<p role="alert" className="jp-error">{error}</p>}{matches&&<div className="jp-quick-results" aria-live="polite">{!matches.length?<p>No matching child found. Check the ID or spelling, or use the standard process for help.</p>:<><p>{matches.length} {matches.length===1?'match':'matches'} · Choose the child physically present.</p>{matches.map(c=><button type="button" key={c.id} disabled={busy||looking} onClick={()=>onOpen(c.id,selected)}><span><strong>{c.name}</strong><small>{c.reference||'No participant ID'} · {c.classroom||'Room not assigned'}</small></span><span>{c.prior_day_unresolved?'Previous day open':(c.location||'not_arrived').replaceAll('_',' ')} →</span></button>)}</>}</div>}<footer className="jp-quick-links">{onFamily&&<button type="button" disabled={busy||looking} onClick={onFamily}>Check in linked siblings together</button>}<button type="button" disabled={busy||looking} onClick={onTeam}>Teacher / volunteer check-in & handover</button></footer><p className="jp-muted">Existing permission, screening, wristband, outing and authorized-pickup checks still apply. A QR identifies a child; it never authorizes pickup.</p></section>
}
