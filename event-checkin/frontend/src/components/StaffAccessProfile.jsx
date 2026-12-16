import {useState} from 'react'
import {STAFF_FEATURES} from '../lib/staffFeatures'
export default function StaffAccessProfile({member,profiles,onSave,busy,error,organizationRole}) {
 const [selected,setSelected]=useState('')
 const inherited=['owner','admin'].includes(organizationRole)
 const profile=profiles.find(p=>p.id===selected)
 const current=member.feature_permissions
 const policy=profile?.feature_permissions || current
 const changes=profile && current != null ? STAFF_FEATURES.filter(([key])=>(current[key]||'none')!==(policy[key]||'none')) : []
 return <section className="tm-access-profile">
  <div className="tm-access-heading"><span className="tm-access-eyebrow">EVENT ACCESS</span><h3>Choose their responsibility</h3><p>Existing access stays unchanged until you save a role.</p></div>
  {error && <p role="alert">{error}</p>}{inherited&&<p role="status"><strong>This person has organization-wide {organizationRole} access.</strong> An event role cannot restrict it. Update their organization role in the directory first.</p>}
  <label className="rd-field-label" htmlFor="staff-access-role">Event role</label>
  <select id="staff-access-role" className="rr-select" value={selected} disabled={busy||!profiles.length||inherited} onChange={e=>setSelected(e.target.value)}><option value="">Keep current access</option>{profiles.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select>
  {profile && <p>{profile.description}</p>}
  <div className="tm-access-preview" aria-label="Access preview"><strong>{profile?'Preview before saving':'Current access'}</strong>
   {policy == null ? <p>Existing role-based access. Nothing has been changed. Selecting a role replaces it with the permissions listed here.</p> : <><p>{profile?.access_level==='view' || (!profile&&member.access_level==='view'&&member.event_role==='manager')?'Read-only event access. ':''}{Object.keys(policy).length} enabled tools. All other tools are blocked.</p><ul>{STAFF_FEATURES.filter(([key])=>policy[key]).map(([key,label])=><li key={key}><span>{label}</span><b>{policy[key]==='manage' && !(member.event_role==='manager'&&member.access_level==='view'&&!profile)?'Manage':'View'}</b></li>)}</ul></>}
   {profile && current != null && <details><summary>{changes.length} tool permissions will change</summary><ul>{changes.map(([key,label])=><li key={key}><span>{label}</span><b>{current[key]||'No access'} → {policy[key]||'No access'}</b></li>)}</ul></details>}
  </div>
  <p className="tm-access-scope">Applies to this event only. Organization roles, paid features, scanner sections and Juniors permissions stay separate. Only organization administrators can grant access.</p>
  {profile && <button type="button" className="rr-btn primary" disabled={busy||inherited} onClick={async()=>{if(await onSave({access_profile:profile.id},`${profile.label} access saved`))setSelected('')}}>{busy?'Saving…':'Save event role'}</button>}
 </section>
}
