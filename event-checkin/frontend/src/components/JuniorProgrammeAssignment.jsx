import {useEffect,useState} from 'react'

// Assignment updates the shared child record; it never records a custody handoff.
export default function JuniorProgrammeAssignment({child,groups,assignedGroup,canEdit,readOnly,busy,call,refresh,onPendingChange,onDraftChange}) {
 const [groupKey,setGroupKey]=useState(assignedGroup?.key||'')
 const [room,setRoom]=useState(child.classroom||'')
 const [saving,setSaving]=useState(false),[error,setError]=useState('')
 useEffect(()=>{setGroupKey(assignedGroup?.key||'');setRoom(child.classroom||'');setError('')},[child.id,child.age_group,child.classroom,assignedGroup?.key])
 const group=groups.find(g=>g.key===groupKey)
 const rooms=group?.classrooms||[]
 const ageGroup=group?.age_groups?.includes(child.age_group)?child.age_group:group?.age_groups?.[0]||group?.label
 const changed=!!group&&(ageGroup!==child.age_group||room!==child.classroom)
 const pending=changed||groupKey!==(assignedGroup?.key||'')||room!==(child.classroom||'')
 const valid=!!group&&rooms.includes(room)
 useEffect(()=>{onPendingChange?.(pending)},[pending,onPendingChange])
 useEffect(()=>{onDraftChange?.({pending,valid,group,room,ageGroup})},[pending,valid,group,room,ageGroup,onDraftChange])
 useEffect(()=>()=>onDraftChange?.(null),[onDraftChange])
 useEffect(()=>()=>onPendingChange?.(false),[onPendingChange])
 async function save(){
  if(!canEdit||readOnly||busy||saving||!group||!rooms.includes(room)||!changed)return
  setSaving(true);setError('')
  try{
   await call(`/children/${child.id}`,'PATCH',{version:child.version,name:child.name,age_group:ageGroup,classroom:room,reason:'Programme group and classroom confirmed by staff before JP drop-off.'})
   await refresh()
  }catch(e){setError(e.message);if(e.status===409)await refresh()}finally{setSaving(false)}
 }
 if(!canEdit)return <section aria-label="Programme group assignment"><p><strong>Programme group:</strong> {assignedGroup?.label||'Not confirmed'}</p>{!assignedGroup&&<p className="jp-warning" role="alert">Ask the help desk to confirm this child’s programme group and classroom before session drop-off.</p>}</section>
 return <fieldset aria-label="Programme group assignment" disabled={busy||saving||readOnly}>
  <legend>Programme group &amp; classroom</legend>
  <p>Confirm the child’s age group and room. Confirm drop-off saves this assignment too, or save it separately below.</p>
  <label>Programme group<select aria-label="Programme group" value={groupKey} onChange={e=>{const next=groups.find(g=>g.key===e.target.value);setGroupKey(e.target.value);setRoom(next?.classrooms?.includes(child.classroom)?child.classroom:next?.classrooms?.length===1?next.classrooms[0]:'');setError('')}}><option value="">Choose the confirmed group</option>{groups.map(g=><option key={g.key} value={g.key}>{g.label}</option>)}</select></label>
  <label>Assigned classroom<select aria-label="Assigned classroom" value={rooms.includes(room)?room:''} onChange={e=>setRoom(e.target.value)}><option value="">Choose a classroom</option>{rooms.map(r=><option key={r}>{r}</option>)}</select></label>
  {group&&!rooms.length&&<p className="jp-warning">No classroom is mapped to this group. Ask an administrator to assign a room in Programme setup.</p>}
  <button type="button" disabled={busy||saving||readOnly||!group||!rooms.includes(room)||!changed} onClick={save}>{saving?'Saving assignment…':'Save group & classroom'}</button>
  {changed&&<p className="jp-warning">This assignment will be saved when you confirm drop-off.</p>}
  {error&&<p role="alert" className="jp-error">{error}</p>}
 </fieldset>
}
