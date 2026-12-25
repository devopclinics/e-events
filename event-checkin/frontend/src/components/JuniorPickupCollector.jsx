import {useEffect,useState} from 'react'
const verified=c=>c.pickup_authorized&&c.adult_verified
export function defaultPickupCollector(collectors=[]){
 const ready=collectors.filter(verified)
 if(ready.length===1)return ready[0].id
 const guardians=collectors.filter(c=>['parent','guardian'].includes(c.relationship?.toLowerCase()))
 if(guardians.length===1)return guardians[0].id
 return collectors.length===1?collectors[0].id:''
}
export default function JuniorPickupCollector({collectors=[],canAdd,isNew,onNewChange,childId}){
 const available=collectors.filter(c=>verified(c)||canAdd)
 const [selected,setSelected]=useState(null),[identity,setIdentity]=useState(false),[adult,setAdult]=useState(false),[authorized,setAuthorized]=useState(false)
 const value=selected===null?defaultPickupCollector(available):available.some(c=>c.id===selected)?selected:''
 const contact=available.find(c=>c.id===value),needsVerification=!!contact&&!verified(contact)&&!isNew
 const signature=JSON.stringify(contact?[contact.id,contact.name,contact.phone,contact.email,contact.adult_verified,contact.pickup_authorized]:null)
 useEffect(()=>{setIdentity(false);setAdult(false);setAuthorized(false)},[childId,signature,isNew])
 const relationshipList='jp-collector-relationships-'+childId
 return <fieldset className="jp-pickup-collector"><legend>Authorized collector</legend>
  <p id="jp-pickup-guidance">{!available.length&&!canAdd?'No verified, authorized adult collector is recorded. Ask the help desk to authorize an adult before pickup. ':''}Saved guardian details are filled in below. Confirm the adult physically present, or choose a different collector.</p>
  <label>Choose collector<select aria-label="Authorized collector" name="contact_id" required disabled={!available.length&&!canAdd} aria-describedby="jp-pickup-guidance" onInvalid={e=>e.target.setCustomValidity('Select the verified, authorized adult who is collecting this child. If they are not listed, ask the help desk.')} value={isNew?'__new__':value} onChange={e=>{e.target.setCustomValidity?.('');setSelected(e.target.value||'');setIdentity(false);setAdult(false);setAuthorized(false);onNewChange(e.target.value==='__new__')}}><option value="">Select saved guardian{canAdd?' or add a collector':''}</option>{available.map(c=><option key={c.id} value={c.id}>{c.name} · {c.relationship.replaceAll('_',' ')}</option>)}{canAdd&&<option value="__new__">+ Add a new authorized collector</option>}</select></label>
  <input type="hidden" name="collector_mode" value={isNew?'new':'existing'}/>
  {!isNew&&contact&&<div className="jp-notice" aria-label="Saved collector details"><strong>{contact.name}</strong><p>{contact.relationship.replaceAll('_',' ')}{contact.phone?' · '+contact.phone:''}</p>{contact.email&&<p>{contact.email}</p>}{needsVerification&&<><p>Use this saved guardian. Verify their adulthood and pickup authorization below; no contact details need retyping.</p><input type="hidden" name="verify_existing_collector" value="yes"/><label className="jp-check"><input name="collector_adult_verified" type="checkbox" required checked={adult} onChange={e=>setAdult(e.target.checked)}/>I verified this saved guardian is an adult (18+)</label><label className="jp-check"><input name="collector_authorization_confirmed" type="checkbox" required checked={authorized} onChange={e=>setAuthorized(e.target.checked)}/>The parent or guardian has authorized this person to collect this child</label></>}</div>}
  {canAdd&&isNew&&<div className="jp-notice"><h3>New collector details</h3><label>Collector full name<input name="collector_name" required maxLength={255} autoComplete="off"/></label><label>Collector phone number<input name="collector_phone" type="tel" required pattern="\+[1-9]\d{7,14}" title="Include + and country code" placeholder="+18327941707" autoComplete="off"/></label><label>Relationship to child<input name="collector_relationship" required maxLength={30} list={relationshipList} placeholder="Parent, aunt, uncle, family friend…"/></label><datalist id={relationshipList}>{['Parent','Guardian','Aunt','Uncle','Grandparent','Adult sibling','Family friend','Chaperone'].map(r=><option key={r} value={r}/>)}</datalist><label className="jp-check"><input name="collector_adult_verified" type="checkbox" required/>I verified this collector is an adult (18+)</label><label className="jp-check"><input name="collector_authorization_confirmed" type="checkbox" required/>The parent or guardian has authorized this person to collect this child</label><p>Confirming pickup saves the collector and the release together. This does not opt them into messages.</p></div>}
  {!canAdd&&!available.length&&<p className="jp-warning">Ask staff with Add/correct children & guardians permission to authorize a collector before pickup.</p>}
  <label className="jp-check"><input name="identity_checked" type="checkbox" required checked={identity} onInvalid={e=>e.target.setCustomValidity('Verify the collector’s identity in person before confirming pickup.')} onChange={e=>{e.target.setCustomValidity('');setIdentity(e.target.checked)}}/>Identity checked in person against the authorized collector</label>
 </fieldset>
}
