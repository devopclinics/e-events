import {useRef,useState} from 'react'
import {juniorCan} from '../utils/juniorPermissions'
import './JuniorPhotoConsent.css'
export const photoChoices=[['declined','No photos or video'],['internal','Internal event records only'],['public','Internal records and public sharing']]
export function JuniorPhotoBadge({consent}){
 const choice=consent?.choice||'not_recorded'
 return <span className={'jp-photo-badge jp-photo-'+choice}>{choice==='public'?'Photos: public sharing allowed':choice==='internal'?'Photos: internal only':choice==='declined'?'No photos / video':'Photo permission not recorded · No photos'}</span>
}
export default function JuniorPhotoConsent({child,config,call,onSaved,contacts=child.contacts||[],disabled=false}){
 const [choice,setChoice]=useState(''),[contact,setContact]=useState(''),[confirmed,setConfirmed]=useState(false),[authority,setAuthority]=useState(false),[saving,setSaving]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const attempt=useRef(null),policy=config.photo_consent_policy||{},eligible=contacts.filter(c=>c.guardian_guest_id&&['parent','guardian','legal_guardian','legal guardian'].includes((c.relationship||'').toLowerCase().trim()))
 const canEdit=(juniorCan(config,'checkin')||juniorCan(config,'children'))&&!config.read_only
 async function save(e){
  e.preventDefault();if(saving||disabled||!canEdit)return;setSaving(true);setError('');setNotice('')
  const body={version:child.version,choice,contact_id:contact,guardian_confirmed:confirmed,guardian_authority_confirmed:authority,policy_revision:policy.revision}
  const signature=JSON.stringify(body);if(attempt.current?.signature!==signature)attempt.current={signature,id:crypto.randomUUID()}
  try{const result=await call(`/children/${child.id}/photo-consent`,'PUT',{...body,request_id:attempt.current.id});attempt.current=null;await onSaved?.(result);setChoice('');setConfirmed(false);setAuthority(false);setNotice('Photography choice saved. Attendance and messages are unchanged.')}
  catch(e){setError(e.message||'Save not confirmed. Refresh the record before continuing.')}
  finally{setSaving(false)}
 }
 return <section className="jp-photo" aria-label={'Photography permission for '+child.name}>
 <div className="jp-photo-heading"><strong>Photography permission</strong><JuniorPhotoBadge consent={child.photo_consent}/></div>
 {child.photo_consent?.recorded_at&&<small>Latest choice recorded {new Date(child.photo_consent.recorded_at).toLocaleString()}{child.photo_consent.guardian_name?' · '+child.photo_consent.guardian_name:''}</small>}
 {child.photo_consent?.wording&&<details><summary>Wording recorded with this choice</summary><p>{child.photo_consent.wording}</p></details>}
 {canEdit&&<details open={policy.enabled&&(!child.photo_consent||child.photo_consent.choice==='not_recorded')?true:undefined}><summary>{policy.enabled?'Record or update with parent / legal guardian':'Withdraw permission with parent / legal guardian'}</summary>
 <form onSubmit={save}><p className="jp-photo-wording">{policy.wording}</p>{!policy.enabled&&<p>New permission collection is paused. You can still record a refusal or withdrawal. Existing restrictions remain visible.</p>}
 <fieldset disabled={saving||disabled}><legend>Parent / guardian’s choice — optional for attendance</legend>{photoChoices.filter(([id])=>policy.enabled||id==='declined').map(([id,label])=><label className="jp-photo-choice" key={id}><input type="radio" name={'photo-choice-'+child.id} value={id} checked={choice===id} required onChange={()=>setChoice(id)}/><span><strong>{label}</strong>{id==='internal'&&<small>Restricted to authorized event staff. No public sharing.</small>}{id==='public'&&<small>Includes websites, social media and promotional materials described above.</small>}</span></label>)}</fieldset>
 <label>Parent / legal guardian<select aria-label="Photography guardian" value={contact} required disabled={saving||disabled} onChange={e=>setContact(e.target.value)}><option value="">Choose the person making this choice</option>{eligible.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select></label>
 {!eligible.length&&<p className="jp-warning">No linked parent / legal guardian is available. Ask intake staff to verify the guardian link. Check-in can continue without photo permission.</p>}
 <label className="jp-photo-choice"><input type="checkbox" required checked={authority} disabled={saving||disabled} onChange={e=>setAuthority(e.target.checked)}/>I verified this person is the child’s parent or legal guardian.</label>
 <label className="jp-photo-choice"><input type="checkbox" required checked={confirmed} disabled={saving||disabled} onChange={e=>setConfirmed(e.target.checked)}/>I explained the uses above and the guardian confirmed this choice.</label>
 {error&&<p role="alert" className="jp-error">{error}</p>}<button className="jp-primary" disabled={saving||disabled||!choice||!contact||!confirmed||!authority}>{saving?'Saving…':'Save photography choice'}</button><p className="jp-photo-help">Not asked or unsure means no photos or video. You can continue check-in without answering. Permission can be changed or withdrawn at the JP desk.</p>
 </form></details>}{notice&&<p role="status">{notice}</p>}
 </section>
}
