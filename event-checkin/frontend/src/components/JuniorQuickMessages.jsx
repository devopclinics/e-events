import {useEffect,useRef,useState} from 'react'
import JuniorParentAttention from './JuniorParentAttention'
import {fillMessage} from './juniorQuickMessages.mjs'
import './JuniorQuickMessages.css'

export default function JuniorQuickMessages({call,children=[],eventName,config,initialVolunteerIds=null}) {
 const [library,setLibrary]=useState(null),[audience,setAudience]=useState(''),[choice,setChoice]=useState('')
 const [title,setTitle]=useState(''),[subject,setSubject]=useState(''),[body,setBody]=useState(''),[station,setStation]=useState(''),[time,setTime]=useState('')
 const [people,setPeople]=useState([]),[selected,setSelected]=useState([]),[search,setSearch]=useState(''),[childId,setChildId]=useState('')
 const [parentDraft,setParentDraft]=useState(null),[review,setReview]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const flight=useRef(false),attempt=useRef(null),saveAttempt=useRef(null),alive=useRef(true),recipientsLoading=useRef(0),initialApplied=useRef(false)
 function choose(row) {setChoice(row?.id||'');setTitle(row?.title||'');setSubject(row?.subject||'');setBody(row?.body||'');setReview(false);setNotice('')}
 async function load() {
  try {const data=await call('/message-templates');if(!alive.current)return;setLibrary(data);const first=initialVolunteerIds!==null&&data.audiences.includes('volunteer')?'volunteer':data.audiences[0];setAudience(first||'');choose(data.templates.find(t=>t.audience===first))}
  catch(e){if(alive.current)setError(e.message)}
 }
 useEffect(()=>{alive.current=true;load();return()=>{alive.current=false;recipientsLoading.current++}},[call])
 useEffect(()=>{
  const generation=++recipientsLoading.current;setPeople([]);setSelected([])
  if(audience!=='volunteer')return
  call('/team').then(data=>{if(alive.current&&generation===recipientsLoading.current){const active=data.people.filter(p=>p.active);setPeople(active);if(!initialApplied.current&&initialVolunteerIds!==null){setSelected(active.filter(p=>initialVolunteerIds.includes(p.event_user_id)).map(p=>p.event_user_id));initialApplied.current=true}}}).catch(e=>{if(alive.current&&generation===recipientsLoading.current)setError(e.message)})
 },[audience,call])
 if(!library)return <section className="jp-panel"><h2>Send a message</h2>{error?<><p role="alert">{error}</p><button onClick={load}>Try again</button></>:<p>Loading saved messages…</p>}</section>
 const available=library.templates.filter(t=>t.audience===audience)
 const draft=fillMessage(body,{event_name:eventName,station:station.trim(),time:time.trim()})
 const missing=['station','time'].filter(key=>new RegExp('{{\\s*'+key+'\\s*}}').test(draft))
 const unresolved=draft.replace(audience==='parent'?/{{\s*child_name\s*}}/g:/$^/g,'').includes('{{')
 const child=children.find(c=>c.id===childId)
 const contacts=people.filter(p=>selected.includes(p.event_user_id))
 const invalid=draft.length>1500||!body.trim()||!subject.trim()||!!missing.length||unresolved||(audience==='parent'?!child:!contacts.length)
 const defaultParent=library.templates.find(t=>t.id==='parent-attention')?.body
 async function save() {
  if(flight.current||config.read_only)return
  flight.current=true;setBusy(true);setError('');setNotice('')
  const payload={audience,title,subject,body},signature=JSON.stringify(payload)
  if(!saveAttempt.current||saveAttempt.current.signature!==signature)saveAttempt.current={id:crypto.randomUUID(),signature}
  try {const row=await call('/message-templates','POST',{...payload,id:saveAttempt.current.id});if(!alive.current)return;setLibrary(prev=>({...prev,templates:[...prev.templates.filter(t=>t.id!==row.id),row]}));setChoice(row.id);saveAttempt.current=null;setNotice('Message saved for reuse in this event. No message was sent.')}
  catch(e){if(alive.current)setError(e.message)}finally{flight.current=false;if(alive.current)setBusy(false)}
 }
 async function send() {
  if(flight.current||invalid||config.read_only)return
  flight.current=true;setBusy(true);setError('')
  const payload={event_user_ids:selected.slice().sort(),subject:subject.trim(),body:draft.trim()},signature=JSON.stringify(payload)
  if(!attempt.current||attempt.current.signature!==signature)attempt.current={id:crypto.randomUUID(),signature}
  try {await call('/team/message','POST',{...payload,request_id:attempt.current.id});if(!alive.current)return;attempt.current=null;setReview(false);setNotice(config.practice_mode?'Practice message recorded. No volunteer was contacted.':'Message queued for the selected volunteers. Check Coverage & messages for delivery.')}
  catch(e){if(alive.current)setError(e.message)}finally{flight.current=false;if(alive.current)setBusy(false)}
 }
 if(parentDraft)return <JuniorParentAttention key={parentDraft.child.id} child={parentDraft.child} call={call} initialMessage={parentDraft.body} initialSubject={parentDraft.subject} onClose={()=>setParentDraft(null)}/>
 return <section className="jp-panel jp-quick-messages"><div className="jp-row"><div><span className="jp-eyebrow">Choose · Personalize · Review · Send</span><h2>Send a message</h2></div></div><p>Pick a saved message and select the people who need it. Nothing is sent until you confirm.</p>
 {config.practice_mode&&<p className="jp-notice">Practice event · all messages stay paused. No parents or volunteers are contacted.</p>}
 {error&&<p role="alert" className="jp-error">{error}</p>}{notice&&<p role="status" className="jp-success">{notice}</p>}
 {config.read_only&&<p className="jp-notice">View-only access. Ask an event Admin to send this message.</p>}{review?<><h3>Review before sending</h3><p><strong>To:</strong> {contacts.map(p=>p.name+' ('+p.email+')').join(', ')}</p><p><strong>Channel:</strong> Email</p><p><strong>Subject:</strong> {subject}</p><pre className="jp-quick-preview">{draft}</pre><button disabled={busy} onClick={()=>setReview(false)}>Back to edit</button><button className="jp-primary" disabled={busy||invalid||config.read_only} onClick={send}>{busy?'Recording…':config.practice_mode?'Record practice message':'Send to selected volunteers'}</button></>:<form onSubmit={e=>{e.preventDefault();setNotice('');if(invalid||config.read_only)return;if(audience==='parent')setParentDraft({child,body:draft===defaultParent?'':draft,subject:subject.trim()});else setReview(true)}}><fieldset disabled={busy||config.read_only}>
 <div className="jp-quick-grid"><label>Who is this for?<select aria-label="Who is this for?" value={audience} onChange={e=>{setAudience(e.target.value);setSelected([]);setChildId('');setSearch('');choose(library.templates.find(t=>t.audience===e.target.value))}}>{library.audiences.map(a=><option key={a} value={a}>{a==='parent'?'Parents / guardians':'Volunteers'}</option>)}</select></label>
 <label>Saved message<select aria-label="Saved message" value={choice} onChange={e=>choose(available.find(t=>t.id===e.target.value))}>{available.map(t=><option key={t.id} value={t.id}>{t.title}</option>)}<option value="">Write a new message</option></select></label></div>
 <label>Email subject<input required maxLength={160} value={subject} onChange={e=>setSubject(e.target.value)}/></label>
 <label>Message<textarea required maxLength={1500} rows={5} value={body} onChange={e=>setBody(e.target.value)}/></label>
 <p className="jp-muted">You can personalize the text for this send. Saving a copy keeps it available for this event.</p>
 {/{{\s*station\s*}}/.test(body)&&<label>Station / classroom<input required maxLength={120} value={station} onChange={e=>setStation(e.target.value)}/></label>}
 {/{{\s*time\s*}}/.test(body)&&<label>Rotation / meeting time<input required maxLength={120} value={time} onChange={e=>setTime(e.target.value)} placeholder="For example: today at 2:00 PM, event local time"/></label>}
 {library.can_save&&<details><summary>Save as a reusable message</summary><label>Saved message name<input maxLength={80} value={title} onChange={e=>setTitle(e.target.value)}/></label><button type="button" disabled={busy||config.read_only||!title.trim()||!body.trim()||!subject.trim()} onClick={save}>Save a new copy</button><p>Available to authorized staff in this event. The original message is kept.</p></details>}
 <h3>Choose recipients</h3>{draft.length>1500&&<p className="jp-warning">Shorten the personalized message to 1,500 characters before sending.</p>}
 <label>{audience==='parent'?'Find the child':'Find a volunteer'}<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder={audience==='parent'?'Search child name, classroom or badge reference':'Search name or email'}/></label>
 {audience==='parent'?<><p>Select the child, then choose their verified guardians on the next step. The staff reason stays private by default.</p>{search.trim()&&<div className="jp-quick-recipients">{children.filter(c=>(c.name+' '+(c.reference||'')+' '+(c.classroom||'')).toLowerCase().includes(search.toLowerCase())).map(c=><label key={c.id}><input type="radio" name="message-child" checked={childId===c.id} onChange={()=>setChildId(c.id)}/>{c.name} · {c.classroom||'No classroom'} · {c.location.replaceAll('_',' ')}</label>)}</div>}{child&&<p>Selected child: <strong>{child.name}</strong></p>}<p className="jp-muted">SMS and email start selected. WhatsApp is available for the approved default attention message; custom messages use SMS/email.</p></>:<><p>Email to selected event volunteers. Existing scheduled reminders keep their own channel settings.</p><div className="jp-quick-recipients">{people.filter(p=>(p.name+' '+p.email).toLowerCase().includes(search.toLowerCase())).map(p=><label key={p.event_user_id}><input type="checkbox" checked={selected.includes(p.event_user_id)} onChange={()=>setSelected(prev=>prev.includes(p.event_user_id)?prev.filter(id=>id!==p.event_user_id):[...prev,p.event_user_id])}/><span>{p.name}<small>{p.email}</small></span></label>)}</div><p>{selected.length} volunteers selected</p></>}
 {!!missing.length&&<p className="jp-warning">Fill in the station and time requested by this message.</p>}
 {unresolved&&!missing.length&&<p className="jp-warning">Resolve the message placeholders before continuing.</p>}
 <button type="submit" className="jp-primary" disabled={busy||invalid||config.read_only}>{audience==='parent'?'Choose guardians & review':'Review message'}</button>
 </fieldset></form>}</section>
}
