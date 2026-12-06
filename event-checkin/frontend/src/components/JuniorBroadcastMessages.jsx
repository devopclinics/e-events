import {useState,useEffect,useRef} from 'react'
import {juniorCan} from '../utils/juniorPermissions'
import {fillMessage} from './juniorQuickMessages.mjs'
import JuniorBroadcastHistory from './JuniorBroadcastHistory'
import './JuniorQuickMessages.css'
const channelNames={email:'Email',sms:'SMS',whatsapp:'WhatsApp'}
const automatic=new Set(['event_name','child_name','parent_name','volunteer_name'])
export default function JuniorBroadcastMessages({call,eventName,config,initialVolunteerIds=null,initialParentIds=null,childId=null}){
 const audiences=[...(juniorCan(config,'messages')?['parent','uploaded']:[]),...(juniorCan(config,'volunteers')?['volunteer']:[])]
 const [audience,setAudience]=useState(initialParentIds!==null&&audiences.includes('parent')?'parent':initialVolunteerIds!==null&&audiences.includes('volunteer')?'volunteer':audiences[0])
 const [recipientText,setRecipientText]=useState(''),[uploadPermission,setUploadPermission]=useState(false)
 const [library,setLibrary]=useState(null),[options,setOptions]=useState(null),[scope,setScope]=useState('selected')
 const [choice,setChoice]=useState(''),[title,setTitle]=useState(''),[subject,setSubject]=useState(''),[body,setBody]=useState('')
 const [channels,setChannels]=useState(['email','sms']),[selected,setSelected]=useState(initialParentIds||initialVolunteerIds||[]),[search,setSearch]=useState('')
 const [station,setStation]=useState(''),[time,setTime]=useState(''),[waRef,setWaRef]=useState(''),[waValues,setWaValues]=useState({})
 const [preview,setPreview]=useState(null),[ack,setAck]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [consents,setConsents]=useState([]),[permissionConfirmed,setPermissionConfirmed]=useState(false),[historyOpen,setHistoryOpen]=useState(false),[historyVersion,setHistoryVersion]=useState(0)
 const alive=useRef(true),generation=useRef(0),inflight=useRef(false),sendAttempt=useRef(null),saveAttempt=useRef(null)
 const editable=!config.read_only
 function choose(t){setWaRef('');setWaValues({});setChoice(t?.id||'');setTitle(t?.title||'');setSubject(t?.subject||'');setBody(t?.body||'');setStation('');setTime('');setNotice('')}
 async function loadOptions(current=audience){
  const request=++generation.current;setOptions(null);setError('')
  try{const data=await call('/broadcasts/options?audience='+current+(current==='parent'&&childId?'&child_id='+encodeURIComponent(childId):''));if(alive.current&&request===generation.current){setOptions(data);setSelected(previous=>previous.filter(id=>data.people.some(p=>p.id===id)))}}
  catch(e){if(alive.current&&request===generation.current)setError(e.message)}
 }
 useEffect(()=>{alive.current=true;call('/message-templates').then(data=>{if(alive.current)setLibrary(data)}).catch(e=>{if(alive.current)setError(e.message)});return()=>{alive.current=false;generation.current++}},[call])
 useEffect(()=>{setError('');setPreview(null);setAck(false);setWaRef('');setWaValues({});setConsents([]);setPermissionConfirmed(false);setHistoryOpen(false);loadOptions()},[audience,call])
 useEffect(()=>{if(library)choose(library.templates.find(t=>t.audience===audience))},[Boolean(library),audience])
 const people=options?.people||[]
 const chosen=scope==='all'?people:people.filter(p=>selected.includes(p.id))
 const filtered=people.filter(p=>(p.name+' '+p.children.join(' ')+' '+(p.email||'')).toLowerCase().includes(search.toLowerCase()))
 const draft=fillMessage(body,{station:station.trim(),time:time.trim()})
 const unresolved=draft.replace(/{{\s*(event_name|child_name|parent_name|volunteer_name)\s*}}/g,'').includes('{{')
 const waTemplate=options?.whatsapp_templates.find(t=>t.ref===waRef)
 const waParams={...waValues}
 for(const key of ['station','time'])if(!waParams[key]&&({station,time})[key].trim())waParams[key]=({station,time})[key].trim()
 const usesText=channels.some(c=>c==='email'||c==='sms')
 const invalid=!editable||busy||!options||(channels.includes('email')&&!subject.trim())||(usesText&&(!draft.trim()||draft.length>1500||unresolved))||!channels.length||(audience==='uploaded'?(!recipientText.trim()||!uploadPermission||channels.includes('email')):!chosen.length)||(channels.includes('whatsapp')&&(!waTemplate||(waTemplate.variables||[]).some(k=>!automatic.has(k)&&!waParams[k]?.trim())))
 const payload=()=>({audience,...(audience==='uploaded'?{recipient_text:recipientText,phone_permission_confirmed:uploadPermission}:{}),...(audience==='parent'&&childId?{child_id:childId}:{}),scope,recipient_ids:scope==='all'?[]:selected.slice().sort(),channels:channels.slice().sort(),subject:subject.trim()||'Festio Juniors update',body:usesText?draft.trim():'WhatsApp announcement',whatsapp_template_ref:channels.includes('whatsapp')?waRef:null,whatsapp_values:channels.includes('whatsapp')?waParams:{}})
 async function run(action){
  if(inflight.current)return
  inflight.current=true;setBusy(true);setError('');setNotice('')
  try{await action()}catch(e){if(alive.current)setError(e.message)}finally{inflight.current=false;if(alive.current)setBusy(false)}
 }
 async function review(e){e.preventDefault();if(invalid)return;await run(async()=>{const data=payload(),result=await call('/broadcasts/preview','POST',data);if(alive.current){setPreview({...result,draft:data});setAck(false)}})}
 async function send(){
  if(!preview||!preview.delivery_count||(!ack&&preview.skipped.length)||!editable)return
  await run(async()=>{
   const data={...preview.draft,preview_token:preview.preview_token,confirmed:true,acknowledge_skips:ack},signature=JSON.stringify(data)
   if(!sendAttempt.current||sendAttempt.current.signature!==signature)sendAttempt.current={signature,id:crypto.randomUUID()}
   const result=await call('/broadcasts/send','POST',{...data,request_id:sendAttempt.current.id})
   if(alive.current){sendAttempt.current=null;setPreview(null);setNotice(config.practice_mode?result.delivery_count+' practice deliveries recorded. Nobody was contacted.':result.delivery_count+' deliveries queued. Check delivery history for the outcome.');setHistoryVersion(v=>v+1)}
  })
 }
 async function save(){
  if(!editable)return
  await run(async()=>{
   const data={audience,title:title.trim(),subject:subject.trim(),body:body.trim()},signature=JSON.stringify(data)
   if(!saveAttempt.current||saveAttempt.current.signature!==signature)saveAttempt.current={signature,id:crypto.randomUUID()}
   const saved=await call('/message-templates','POST',{...data,id:saveAttempt.current.id})
   if(alive.current){setLibrary(previous=>({...previous,templates:[...previous.templates.filter(t=>t.id!==saved.id),saved]}));setChoice(saved.id);saveAttempt.current=null;setNotice('Reusable message saved for this event. No messages were sent.')}
  })
 }
 async function recordPermission(){
  if(!editable||!permissionConfirmed)return
  await run(async()=>{
   const phones=Object.fromEntries(chosen.filter(p=>p.phone).map(p=>[p.id,p.phone]))
   await call('/broadcasts/volunteer-permissions','POST',{request_id:crypto.randomUUID(),phones,channels:consents,confirmed_permission:true})
   if(alive.current){setPermissionConfirmed(false);await loadOptions();setNotice('Selected volunteers’ current phone permissions were recorded. No messages were sent.')}
  })
 }
 if(!library)return <section className="jp-panel"><h2>Send a message</h2>{error?<p role="alert">{error}</p>:<p>Loading saved messages…</p>}</section>
 return <section className="jp-panel jp-quick-messages"><span className="jp-eyebrow">Audience · Channels · Review · Send</span><h2>Send a message</h2><p>Send an announcement to selected people or everyone in this event. A message never records custody, pickup or volunteer attendance.</p>
 {config.practice_mode&&<p className="jp-notice">Practice event · no parent or volunteer messages are sent.</p>}
 {!editable&&<p className="jp-notice">View-only access. Ask an Admin to send the message.</p>}
 {error&&<p role="alert" className="jp-error">{error}</p>}{notice&&<p role="status" className="jp-success">{notice}</p>}
 {preview?<section aria-label="Review broadcast"><h3>Review before sending</h3><p><strong>{preview.draft.scope==='all'?'Everyone':'Selected people'} · {preview.people_count} {audience==='uploaded'?'uploaded phone recipients':audience==='parent'?'parents / guardians':'volunteers'}</strong></p>{audience==='uploaded'&&<p>{preview.duplicates_removed} duplicate numbers removed. Estimated message credits: {preview.estimated_credits ?? "calculated when sending"}. Uploaded recipients are not added to Guests or JP contacts.</p>}<div className="jp-broadcast-counts">{channels.map(c=><span key={c}>{channelNames[c]}: <strong>{preview.deliveries.filter(d=>d.channel===c).length} ready</strong></span>)}<span>{preview.skipped.length} skipped</span></div><p>Shared recipients are combined so the same address receives one delivery per channel. Each person’s address is kept private. Ready means ready to queue; delivery still depends on provider acceptance and available credits.</p>
 <details open={preview.delivery_count<=5}><summary>Outgoing messages ({preview.delivery_count} deliveries)</summary>{preview.deliveries.map((d,i)=><details className="jp-broadcast-preview" key={i}><summary>{channelNames[d.channel]} · {d.recipient_name} · {d.recipient}</summary>{d.channel==='email'&&<p>Subject: {d.subject}</p>}<pre className="jp-quick-preview">{d.body}</pre></details>)}</details>
 {!!preview.skipped.length&&<><details><summary>Skipped deliveries ({preview.skipped.length}) · review why</summary>{preview.skipped.map((s,i)=><p key={i}>{s.name} · {channelNames[s.channel]} · {s.reason}</p>)}</details><label className="jp-broadcast-check"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>I reviewed the skipped deliveries. Send only the ready deliveries shown above.</label></>}
 {!preview.delivery_count&&<p className="jp-warning">No deliveries are ready. Go back and resolve the contact or channel issues.</p>}
 <button disabled={busy} onClick={()=>setPreview(null)}>Back to edit</button><button className="jp-primary" disabled={busy||!preview.delivery_count||(!ack&&!!preview.skipped.length)||!editable} onClick={send}>{busy?'Recording…':config.practice_mode?'Record '+preview.delivery_count+' practice deliveries':'Send '+preview.delivery_count+' deliveries'}</button></section>:<form onSubmit={review}><fieldset disabled={busy||!editable}>
 <div className="jp-quick-grid"><label>Who is this for?<select aria-label="Who is this for?" value={audience} onChange={e=>{setAudience(e.target.value);setSelected([]);setScope('selected');setSearch('');setChannels(e.target.value==='uploaded'?['sms']:['email','sms'])}}>{audiences.map(a=><option key={a} value={a}>{a==='uploaded'?'Upload or paste phone list':a==='parent'?'Parents / guardians':'Volunteers'}</option>)}</select></label><label>Saved message<select aria-label="Saved message" value={choice} onChange={e=>choose(library.templates.find(t=>t.id===e.target.value))}>{library.templates.filter(t=>t.audience===audience).map(t=><option key={t.id} value={t.id}>{t.title}</option>)}<option value="">Write a new message</option></select></label></div>
 <fieldset className="jp-broadcast-channel"><legend>Send by</legend>{Object.entries(channelNames).filter(([key])=>audience!=='uploaded'||key!=='email').map(([key,name])=><label className="jp-broadcast-check" key={key}><input type="checkbox" checked={channels.includes(key)} onChange={()=>setChannels(prev=>prev.includes(key)?prev.filter(c=>c!==key):[...prev,key])}/>{name}</label>)}</fieldset>
 {channels.includes('email')&&<label>Email subject<input required maxLength={160} value={subject} onChange={e=>setSubject(e.target.value)}/></label>}{usesText&&<label>Email / SMS message<textarea required maxLength={1500} rows={5} value={body} onChange={e=>setBody(e.target.value)}/></label>}
 {usesText&&/{{\s*station\s*}}/.test(body)&&<label>Station / classroom<input required maxLength={120} value={station} onChange={e=>setStation(e.target.value)}/></label>}{usesText&&/{{\s*time\s*}}/.test(body)&&<label>Rotation / meeting time<input required maxLength={120} value={time} onChange={e=>setTime(e.target.value)} placeholder="For example: today at 2 PM, event local time"/></label>}
 {channels.includes('whatsapp')&&<section><label>Approved WhatsApp template<select aria-label="Approved WhatsApp template" value={waRef} onChange={e=>{setWaRef(e.target.value);setWaValues({})}}><option value="">Choose approved wording</option>{options?.whatsapp_templates.map(t=><option key={t.ref} value={t.ref}>{t.name}</option>)}</select></label><p>WhatsApp uses this approved wording. Email/SMS use your message above. Review every channel before sending.</p>{waTemplate&&<><pre className="jp-quick-preview">{waTemplate.body}</pre>{waTemplate.variables.filter(k=>!automatic.has(k)).map(k=><label key={k}>WhatsApp {k}<input required maxLength={300} value={waParams[k]||''} onChange={e=>setWaValues(prev=>({...prev,[k]:e.target.value}))}/></label>)}<p>Names and event details are filled for each recipient.</p></>}{options&&!options.whatsapp_templates.length&&<p className="jp-warning">No approved utility WhatsApp template is available for this event.</p>}{!!options?.whatsapp_pending?.length&&<p className="jp-muted">Awaiting WhatsApp approval: {options.whatsapp_pending.map(t=>t.name).join(', ')}. Refresh recipients after approval.</p>}</section>}
 {audience==='uploaded'?<section aria-label="Upload phone recipients"><h3>Upload or paste phone numbers</h3><p>Upload CSV or TXT, paste an Excel column, or paste a table with a Phone header. US and Canadian numbers can use 10 digits. Other countries need + and the country code. Up to 1,000 rows. Recipients stay separate from Guests and JP contacts.</p><label>Upload CSV or text<input type="file" accept=".csv,.txt,.tsv" onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;if(file.size>100000){setError('Use a file smaller than 100 KB.');return}try{setRecipientText(await file.text());setUploadPermission(false);setError('')}catch{setError('Could not read this file. Paste the numbers instead.')}}}/></label><label>Phone list<textarea rows={8} maxLength={100000} value={recipientText} onChange={e=>{setRecipientText(e.target.value);setUploadPermission(false)}} placeholder={'Phone\n(301) 703-6003\n+18327941707'}/></label><label className="jp-broadcast-check"><input type="checkbox" checked={uploadPermission} onChange={e=>setUploadPermission(e.target.checked)}/>I have permission to send this message to these numbers using the selected channels.</label><p>Review will remove duplicates and show incomplete numbers before anything is sent.</p></section>:<> <div className="jp-row"><h3>Choose recipients</h3><button type="button" disabled={busy} onClick={()=>loadOptions()}>Refresh recipients</button></div><div className="jp-broadcast-scope"><label className="jp-broadcast-check"><input type="radio" name="broadcast-scope" checked={scope==='selected'} onChange={()=>setScope('selected')}/>Selected people</label><label className="jp-broadcast-check"><input type="radio" name="broadcast-scope" checked={scope==='all'} onChange={()=>{setScope('all');setSearch('')}}/>Everyone ({people.length})</label></div>
 <p>{audience==='parent'?(childId?'Parents / guardians linked to this child. General messages are available before JP drop-off.':'Parents / guardians linked to this event’s Junior records, including children who are not currently at JP.'):'Active Juniors volunteers in this event, including those who are off duty.'} Phone channels require recorded permission.</p>
 {!options?<><p>Loading recipients…</p>{error&&<button type="button" onClick={()=>loadOptions()}>Refresh recipients</button>}</>:!people.length?<p>No recipients are available in this audience. Review Juniors contacts or volunteer setup.</p>:scope==='all'?<p className="jp-notice"><strong>Everyone selected · {people.length} people.</strong> The preview will show ready deliveries and anyone blocked by missing contacts or permission.</p>:<><label>Find recipients<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search name, child or email"/></label><button type="button" onClick={()=>setSelected(prev=>[...new Set([...prev,...filtered.map(p=>p.id)])])}>Select visible people</button><button type="button" onClick={()=>setSelected([])}>Clear selection</button><div className="jp-quick-recipients">{filtered.map(p=><label key={p.id}><input type="checkbox" checked={selected.includes(p.id)} onChange={()=>setSelected(prev=>prev.includes(p.id)?prev.filter(id=>id!==p.id):[...prev,p.id])}/><span>{p.name}<small>{p.children.join(', ')||p.email||'Email missing'} · {p.phone||'Phone missing'}</small><small>{channels.map(c=>channelNames[c]+': '+(p.blockers[c]||'ready')).join(' · ')}</small></span></label>)}</div></>}
 <p><strong>{chosen.length} people selected</strong> · Private individual deliveries · No shared recipient list</p>
 </>}
 {audience==='volunteer'&&chosen.some(p=>p.phone)&&<details><summary>Record volunteer phone permissions</summary><p>This applies to the {chosen.filter(p=>p.phone).length} selected volunteers with saved phone numbers. A saved phone number alone is not permission. These permissions apply to announcements from this screen; scheduled shift reminders keep their own settings.</p>{['sms','whatsapp'].map(c=><label className="jp-broadcast-check" key={c}><input type="checkbox" checked={consents.includes(c)} onChange={()=>setConsents(prev=>prev.includes(c)?prev.filter(v=>v!==c):[...prev,c])}/>{channelNames[c]} permitted</label>)}<label className="jp-broadcast-check"><input type="checkbox" checked={permissionConfirmed} onChange={e=>setPermissionConfirmed(e.target.checked)}/>I confirmed these phone permissions with the selected volunteers.</label><button type="button" disabled={!permissionConfirmed||busy} onClick={recordPermission}>Save selected phone permissions</button><p>Unselected channels will be recorded as not permitted. Changing the saved phone requires permission to be recorded again.</p></details>}
 {library.can_save&&audience!=='uploaded'&&<details><summary>Save as a reusable message</summary><label>Saved message name<input maxLength={80} value={title} onChange={e=>setTitle(e.target.value)}/></label><button type="button" disabled={!title.trim()||!body.trim()||!subject.trim()||busy} onClick={save}>Save a new copy</button><p>Saving wording never sends a message. Channel and recipient choices are reviewed separately for each send.</p></details>}
 {usesText&&unresolved&&<p className="jp-warning">Fill in the station and time, or resolve unknown message placeholders.</p>}
 <button className="jp-primary" disabled={invalid} type="submit">Review recipients & channels</button>
 </fieldset></form>}
 <details onToggle={e=>{if(e.target===e.currentTarget)setHistoryOpen(e.currentTarget.open)}}><summary>Broadcast delivery history</summary>{historyOpen&&<JuniorBroadcastHistory key={audience+historyVersion} call={call} audience={audience}/>}</details>
 </section>
}
