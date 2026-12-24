import {useEffect,useRef,useState} from 'react'
import './JuniorEntryTables.css'
const makeRows=names=>(names.length?names:['']).map(name=>({key:crypto.randomUUID(),name}))
export default function JuniorClassroomSettings({config,call,reload,busy,onDirtyChange}) {
  const [rows,setRows]=useState(()=>makeRows(config.classrooms))
  const [baseline,setBaseline]=useState(()=>config.classrooms)
  const [saving,setSaving]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState('')
  const [renaming,setRenaming]=useState(false)
  const edited=useRef(false)
  const current=JSON.stringify(config.classrooms)
  useEffect(()=>{if(!edited.current){setRows(makeRows(config.classrooms));setBaseline(config.classrooms)}},[current])
  const entered=rows.map(row=>row.name.trim()).filter(Boolean)
  const rooms=[...new Set(entered)]
  const duplicate=rooms.length!==entered.length
  const changed=JSON.stringify(rooms)!==JSON.stringify(baseline)
  useEffect(()=>{onDirtyChange?.(changed||duplicate||renaming)},[changed,duplicate,renaming,onDirtyChange])
  const disabled=saving||busy||config.read_only||renaming
  function edit(next){edited.current=true;setRows(next);setSaved('');setError('')}
  async function save(e) {
    e.preventDefault();if(disabled||duplicate)return
    setSaving(true);setError('');setSaved('')
    try {
      const result=await call('/classrooms','PUT',{classrooms:rooms,expected_classrooms:baseline})
      setRows(makeRows(result.classrooms));setBaseline(result.classrooms);edited.current=false
      setSaved(`${result.classrooms.length} classroom${result.classrooms.length===1?'':'s'} saved for this event.`)
      try{await reload()}catch{setError('Classrooms were saved. Refresh the page to reload the rest of the workspace.')}
    } catch(err) {setError(err.message)} finally {setSaving(false)}
  }
  return <section className="jp-classroom-settings" aria-label="Classroom settings"><h3>Classrooms</h3><p>{config.practice_mode?'You are editing practice classrooms. Live event classrooms are separate.':'These classrooms belong to the selected event.'} Enter one classroom per row, then save here.</p><form onSubmit={save} className="jp-entry-form"><div className="jp-entry-scroll"><table className="jp-entry-table jp-classroom-entry-table" aria-label="Classrooms"><thead><tr><th scope="col">#</th><th scope="col">Classroom name</th><th scope="col">Remove</th></tr></thead><tbody>{rows.map((row,index)=><tr key={row.key}><td>{index+1}</td><td><input aria-label={`Classroom ${index+1} name`} value={row.name} maxLength={100} disabled={disabled} placeholder="e.g. Room A" onChange={e=>edit(rows.map(r=>r.key===row.key?{...r,name:e.target.value}:r))} onKeyDown={e=>{if(e.key==='Enter')e.preventDefault()}}/></td><td><button type="button" disabled={disabled} aria-label={`Remove classroom row ${index+1}`} onClick={()=>edit(rows.length===1?makeRows([]):rows.filter(r=>r.key!==row.key))}>×</button></td></tr>)}</tbody></table></div><button type="button" disabled={disabled||rows.length>=100} onClick={()=>edit([...rows,...makeRows([])])}>+ Add classroom row</button><p aria-live="polite">{changed||duplicate?'Unsaved classroom changes.':`${baseline.length} saved classroom${baseline.length===1?'':'s'}.`}</p>{duplicate&&<p className="jp-error" role="alert">Each classroom needs a unique name. Remove or rename the duplicate row.</p>}{JSON.stringify(baseline)!==current&&edited.current&&<p className="jp-warning">Saved classrooms changed while you were editing. Your draft is retained. Reset to saved to load the latest list.</p>}<div className="jp-row"><button className="jp-primary" type="submit" disabled={disabled||!changed||duplicate}>{saving?'Saving classrooms…':'Save classrooms'}</button>{(changed||duplicate||JSON.stringify(baseline)!==current)&&<button type="button" disabled={disabled} onClick={()=>{edited.current=false;setBaseline(config.classrooms);setRows(makeRows(config.classrooms));setError('');setSaved('')}}>Reset to saved</button>}</div>{error&&<p className="jp-error" role="alert">{error}</p>}{saved&&<p role="status" className="jp-success">{saved}</p>}</form><p>To change an existing name and update its linked assignments, use Rename classroom.</p><button type="button" disabled={saving||busy||config.read_only||changed||duplicate||renaming} onClick={()=>setRenaming(true)}>Rename classroom</button>{renaming&&<ClassroomRenameForm rooms={config.classrooms} call={call} disabled={busy||config.read_only} onClose={()=>setRenaming(false)} onApplied={async result=>{edited.current=false;setBaseline(result.classrooms);setRows(makeRows(result.classrooms));setRenaming(false);setSaved('Classrooms renamed. Linked assignments and name tags now use the new names.');try{await reload()}catch{setError('Classrooms were renamed. Refresh the page to reload the workspace.')}}}/>}<hr/></section>
}

export function ClassroomRenameForm({rooms,call,disabled,onClose,onApplied}) {
  const blank=()=>({key:crypto.randomUUID(),source:rooms[0]||'',target:'',merge_empty:false})
  const [changes,setChanges]=useState(()=>[blank()]),[preview,setPreview]=useState(null)
  const [working,setWorking]=useState(false),[error,setError]=useState('')
  const [requestId,setRequestId]=useState(()=>crypto.randomUUID())
  const locked=disabled||working
  function edit(next){setChanges(next);setPreview(null);setError('');setRequestId(crypto.randomUUID())}
  const payload=changes.map(({source,target,merge_empty})=>({source,target:target.trim(),merge_empty}))
  async function review(e){
    e.preventDefault();if(locked)return;setWorking(true);setError('');setPreview(null)
    try{setPreview(await call('/classrooms/rename/preview','POST',{changes:payload}))}catch(err){setError(err.message)}finally{setWorking(false)}
  }
  async function apply(){
    if(locked||!preview||preview.blockers.length)return;setWorking(true);setError('')
    try{const result=await call('/classrooms/rename/apply','POST',{changes:payload,fingerprint:preview.fingerprint,request_id:requestId});await onApplied(result)}catch(err){setError(err.message)}finally{setWorking(false)}
  }
  return <section aria-label="Rename classrooms" className="jp-entry-form jp-classroom-rename"><h4>Rename classrooms</h4><p>Update children, staff scopes, future shifts, programme groups and name tags together. Existing attendance and sent messages stay in history. Finish pickup and staff handover before renaming occupied rooms.</p><form onSubmit={review}>{changes.map((row,index)=><fieldset key={row.key} disabled={locked}><legend>Rename {index+1}</legend><label>Current classroom<select aria-label={`Current classroom ${index+1}`} value={row.source} onChange={e=>edit(changes.map(r=>r.key===row.key?{...r,source:e.target.value}:r))}>{rooms.map(room=><option key={room}>{room}</option>)}</select></label><label>New classroom name<input aria-label={`New classroom name ${index+1}`} maxLength={100} required value={row.target} onChange={e=>edit(changes.map(r=>r.key===row.key?{...r,target:e.target.value,merge_empty:false}:r))}/></label>{rooms.includes(row.target.trim())&&row.target.trim()!==row.source&&<label><input type="checkbox" checked={row.merge_empty} onChange={e=>edit(changes.map(r=>r.key===row.key?{...r,merge_empty:e.target.checked}:r))}/>Merge the existing empty duplicate classroom</label>}{changes.length>1&&<button type="button" onClick={()=>edit(changes.filter(r=>r.key!==row.key))}>Remove rename {index+1}</button>}</fieldset>)}<div className="jp-row"><button type="button" disabled={locked||changes.length>=rooms.length} onClick={()=>edit([...changes,blank()])}>+ Rename another classroom</button><button type="submit" disabled={locked||payload.some(r=>!r.target||r.source===r.target)}>{working?'Working…':'Preview rename'}</button><button type="button" disabled={working} onClick={onClose}>Cancel rename</button></div></form>{error&&<p role="alert" className="jp-error">{error}</p>}{preview&&<div role="region" aria-label="Rename preview"><h4>Review linked updates</h4><ul>{preview.changes.map(r=><li key={r.source}>{r.source} → <strong>{r.target}</strong></li>)}</ul><p>{preview.counts.children} children · {preview.counts.staff_profiles} staff profiles · {preview.counts.future_shifts} future shifts · {preview.counts.team_groups} team groups · {preview.counts.team_memberships} group memberships · {preview.counts.inventory_locations} inventory locations</p><p>Older schedule imports will resolve the previous room name to the new name.</p>{preview.blockers.map(b=><p key={b} role="alert" className="jp-warning">{b}</p>)}<button type="button" className="jp-primary" disabled={locked||preview.blockers.length>0} onClick={apply}>Apply classroom rename</button></div>}</section>
}
