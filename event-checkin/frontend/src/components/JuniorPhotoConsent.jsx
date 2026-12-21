import {useRef,useState} from 'react'
import {juniorCan} from '../utils/juniorPermissions'
import './JuniorPhotoConsent.css'
const allowed=consent=>consent?.photography_allowed??['yes','internal','public'].includes(consent?.choice)
export function JuniorPhotoBadge({consent}){
 const pending=!consent||consent.choice==='not_recorded',yes=allowed(consent)
 return <span className={'jp-photo-badge '+(yes?'jp-photo-yes':'jp-photo-no')}>{pending?'Photos: not recorded':yes?'Photos: Yes':'Photos: No'}</span>
}
export default function JuniorPhotoConsent({child,config,call,onSaved,contacts=child.contacts||[],disabled=false}){
 const [saving,setSaving]=useState(false),[error,setError]=useState('')
 const attempt=useRef(null),busy=useRef(false),policy=config.photo_consent_policy||{}
 const guardian=contacts.find(c=>c.guardian_guest_id&&['parent','guardian','legal_guardian','legal guardian'].includes((c.relationship||'').toLowerCase().trim()))
 const canEdit=(juniorCan(config,'checkin')||juniorCan(config,'children'))&&!config.read_only
 const pending=!child.photo_consent||child.photo_consent.choice==='not_recorded',yes=allowed(child.photo_consent)
 async function save(choice){
  if(busy.current||disabled||!canEdit||!guardian)return
  busy.current=true;setSaving(true);setError('')
  const body={version:child.version,choice,contact_id:guardian.id,policy_revision:policy.revision}
  const signature=JSON.stringify(body);if(attempt.current?.signature!==signature)attempt.current={signature,id:crypto.randomUUID()}
  try{const result=await call(`/children/${child.id}/photo-consent`,'PUT',{...body,request_id:attempt.current.id});attempt.current=null;await onSaved?.(result)}
  catch(e){setError(e.message||'Could not save. Please refresh and retry.')}
  finally{busy.current=false;setSaving(false)}
 }
 return <section className="jp-photo" aria-label={'Photography permission for '+child.name}>
 <div className="jp-photo-row"><strong title={policy.wording}>Photography allowed?</strong>{canEdit?<div className="jp-photo-options" role="group" aria-label="Photography permission">{[['yes','Yes'],['no','No']].map(([value,label])=><button key={value} type="button" aria-pressed={!pending&&(value==='yes'?yes:!yes)} disabled={saving||disabled||!guardian||value==='yes'&&!policy.enabled} title={guardian?'Record '+guardian.name+'’s answer':'A linked parent or legal guardian is needed'} onClick={()=>save(value)}>{label}</button>)}</div>:<JuniorPhotoBadge consent={child.photo_consent}/>}</div>
 {saving?<small role="status">Saving…</small>:pending?<small>Ask the linked guardian. Unanswered means no photos.</small>:null}
 {!guardian&&canEdit&&<small>A parent or legal guardian needs to be linked at the desk.</small>}
 {!policy.enabled&&canEdit&&<small>New permissions are paused. You can still record No.</small>}
 {error&&<small role="alert" className="jp-error">{error}</small>}
 </section>
}
