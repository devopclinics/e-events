import {matchesStaff,phoneKey} from '../utils/juniorStaffSearch.mjs'
import {useRef,useState} from 'react'
export default function JuniorPendingStaff({rows=[],call,onChanged,disabled,canManage,search='',staffFilter='all',view='cards',sharedPhones=new Map(),onSharedPhone}){
 const [edit,setEdit]=useState(null),[saving,setSaving]=useState(false),[error,setError]=useState('')
 const attempt=useRef(null)
 const visible=rows.filter(p=>(staffFilter==='all'||p.staff_type===staffFilter)&&matchesStaff(p,search))
 const change=(key,value)=>setEdit(p=>({...p,[key]:value}))
 async function save(e){e.preventDefault();setError('');setSaving(true)
  try{
   const body={name:edit.name.trim(),phone:edit.phone.trim()||null,staff_type:edit.staff_type,role:edit.role}
   if(!body.name&&!body.phone)throw new Error('Add a name or phone number for this pending record.')
   if(edit.email?.trim()&&!body.name)throw new Error('Add a name before activating sign-in access.')
   if(edit.id){await call('/team/pending/'+encodeURIComponent(edit.id),'PUT',{...body,version:edit.version,email:edit.email.trim()||null,phone:edit.phone.trim()||null})}
   else{const signature=JSON.stringify(body);if(attempt.current?.signature!==signature)attempt.current={signature,id:crypto.randomUUID()};await call('/team/pending','POST',{request_id:attempt.current.id,rows:[body]});attempt.current=null}
   setEdit(null);await onChanged()
  }catch(e){setError(e.message)}finally{setSaving(false)}
 }
 async function remove(){setSaving(true);setError('');try{await call('/team/pending/'+encodeURIComponent(edit.id),'DELETE',{version:edit.version});setEdit(null);await onChanged()}catch(e){setError(e.message)}finally{setSaving(false)}}
 return <section className="jp-panel jp-pending-staff" aria-label="Staff awaiting contact details"><div className="jp-row"><div><h3>Awaiting contact details <span>({rows.length})</span></h3><p>These people are listed for planning. Sign-in access starts after you add a name and email. These actions send no invitation.</p></div>{canManage&&<button type="button" disabled={disabled||saving} onClick={()=>{setError('');setEdit({name:'',staff_type:'volunteer',role:'volunteer',email:'',phone:''})}}>Add pending staff</button>}</div>
 {visible.length>0&&<div className={'jp-vol-cards'+(view==='list'?' jp-pending-list':'')}>{visible.map(p=><article className="jp-staff-card" key={p.id}><span className="jp-status">{p.name?'Contact pending':'Name pending'}</span><h3>{p.name||'Name pending'}</h3><p>{p.staff_type==='teacher'?'Teacher':'Volunteer'} · {p.role==='admin'?'Admin':p.role==='supervisor'?'Supervisor':'Volunteer access'}</p><p>{p.phone||'Email and phone can be added later'}</p>{sharedPhones.has(phoneKey(p.phone))&&<button type="button" className="jp-shared-phone" onClick={()=>onSharedPhone?.(p.phone)}>Shared number · {sharedPhones.get(phoneKey(p.phone)).length} people</button>}{canManage&&<button type="button" disabled={disabled||saving} onClick={()=>{setError('');setEdit({...p,email:p.email||'',phone:p.phone||''})}}>Edit contact details</button>}</article>)}</div>}
 {edit&&canManage&&<form className="jp-pending-editor" onSubmit={save} aria-label="Pending staff details"><h3>{edit.id?'Update contact details':'Add a person for planning'}</h3><label>Name (optional until activation)<input aria-label="Pending staff name" value={edit.name} disabled={disabled||saving} onChange={e=>change('name',e.target.value)}/></label><label>Position<select aria-label="Pending staff position" value={edit.staff_type} disabled={disabled||saving} onChange={e=>change('staff_type',e.target.value)}><option value="volunteer">Volunteer</option><option value="teacher">Teacher</option></select></label><label>Access when activated<select aria-label="Pending staff role" value={edit.role} disabled={disabled||saving} onChange={e=>change('role',e.target.value)}><option value="volunteer">Volunteer</option><option value="supervisor">Supervisor</option><option value="admin">Admin</option></select></label>
 {edit.id&&<><label>Email (optional until activation)<input aria-label="Pending staff email" type="email" value={edit.email} disabled={disabled||saving} onChange={e=>change('email',e.target.value)}/></label></>}<label>Phone (optional, include country code)<input aria-label="Pending staff phone" type="tel" pattern={/^\+[1-9][0-9]{7,14}$/.source} placeholder="+18327941707" value={edit.phone} disabled={disabled||saving} onChange={e=>change('phone',e.target.value)}/></label>
 {error&&<p className="jp-error" role="alert">{error}</p>}<div className="jp-row"><button type="submit" className="jp-primary" disabled={disabled||saving}>{saving?'Saving…':edit.email?'Save and activate access':'Save pending staff'}</button><button type="button" disabled={saving} onClick={()=>setEdit(null)}>Cancel</button>{edit.id&&<button type="button" disabled={disabled||saving} onClick={remove}>Remove pending record</button>}</div></form>}
 </section>
}
