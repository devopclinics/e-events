import {useEffect,useRef,useState} from 'react'
import JuniorHistoryList from './JuniorHistoryList'
import './JuniorParentAttention.css'
const channelNames={sms:'SMS',email:'Email',whatsapp:'WhatsApp'}
export default function JuniorParentAttention({child,call,onClose,initialMessage='',initialSubject=''}){
 const base='/children/'+child.id+'/attention'
 const [data,setData]=useState(null),[history,setHistory]=useState({items:[],next_cursor:null})
 const [contacts,setContacts]=useState([]),[channels,setChannels]=useState(['sms','email'])
 const [reasonKey,setReasonKey]=useState('general'),[note,setNote]=useState(''),[includeReason,setIncludeReason]=useState(false)
 const customMessage=initialMessage
 const [templateChoice,setTemplateChoice]=useState(''),[review,setReview]=useState(false),[sending,setSending]=useState(false),[error,setError]=useState(''),[recorded,setRecorded]=useState(null)
 const attempt=useRef(null),inFlight=useRef(false),alive=useRef(true)
 async function load(){
  setError('')
  try{
   const [options,past]=await Promise.all([call(base+'/options'),call(base)])
   if(!alive.current)return
   setData(options);setHistory(past)
   setContacts(previous=>previous.length?previous:options.contacts.filter(c=>c.default).map(c=>c.id).length?options.contacts.filter(c=>c.default).map(c=>c.id):options.contacts.slice(0,1).map(c=>c.id))
  }catch(e){if(alive.current)setError(e.message)}
 }
 useEffect(()=>{alive.current=true;load();return()=>{alive.current=false}},[child.id])
 if(!data)return <section className="jp-panel jp-attention" aria-label="Parent attention"><div className="jp-row"><h2>Parent attention</h2><button onClick={onClose}>Close</button></div>{error?<><p role="alert">{error}</p><button onClick={load}>Try again</button></>:<p role="status">Loading verified guardians…</p>}</section>
 const reason=note.trim()||data.reasons.find(r=>r.key===reasonKey)?.text||''
 const approved=data.templates.filter(t=>t.status==='approved'&&!!t.includes_reason===includeReason&&t.ref)
 const selectedTemplate=approved.find(t=>t.ref===templateChoice)||approved[0]
 const selected=data.contacts.filter(c=>contacts.includes(c.id))
 const blockers=[data.presence_blocker,...selected.flatMap(c=>channels.map(channel=>c.blockers[channel]?c.name+': '+c.blockers[channel]:null)),channels.includes('whatsapp')&&!selectedTemplate?'An approved WhatsApp template is required for this message.':null,customMessage&&channels.includes('whatsapp')?'Custom messages use email and SMS. Use the approved default for WhatsApp.':null,initialMessage&&!customMessage.trim()?'Enter the parent message.':null].filter(Boolean)
 if(!selected.length)blockers.push('Choose at least one verified guardian.')
 if(!channels.length)blockers.push('Choose at least one channel.')
 if(!reason)blockers.push('Type the reason for this attention request.')
 const context={event_name:data.event_name,child_name:data.child_name,attention_reason:reason}
 const source=customMessage?'Event: {{event_name}}\nChild: {{child_name}}\n\n'+customMessage+(includeReason?'\n\nReason: {{attention_reason}}\n\nJunior Platform Team':''):includeReason?data.reason_template:data.generic_template
 const preview=source.replace(/{{\s*(\w+)\s*}}/g,(_,key)=>context[key]||'')
 const toggle=(items,key)=>items.includes(key)?items.filter(x=>x!==key):[...items,key]
 async function send(){
  if(inFlight.current||blockers.length)return
  inFlight.current=true;setSending(true);setError('')
  const body={contact_ids:contacts,channels,reason_key:reasonKey,note:note.trim()||null,include_reason:includeReason,whatsapp_template_ref:channels.includes('whatsapp')?selectedTemplate?.ref:null,confirmed:true}
  if(customMessage)body.custom_message=customMessage
  if(initialSubject)body.message_subject=initialSubject
  const signature=JSON.stringify(body)
  if(!attempt.current||attempt.current.signature!==signature)attempt.current={signature,id:crypto.randomUUID()}
  try{
   const result=await call(base,'POST',{...body,request_id:attempt.current.id})
   if(!alive.current)return
   setRecorded(result);setReview(false);attempt.current=null
   setHistory(await call(base))
  }catch(e){if(alive.current)setError(e.message)}
  finally{inFlight.current=false;if(alive.current)setSending(false)}
 }
 return <section className="jp-panel jp-attention" aria-label="Parent attention">
  <div className="jp-row jp-detail-heading"><div><span className="jp-eyebrow">Parent / guardian attention</span><h2>{child.name}</h2></div><button type="button" aria-label="Close parent attention" disabled={sending} onClick={onClose}>Close</button></div>
  {data.practice_mode&&<p className="jp-notice">Practice mode — no parent messages will be sent.</p>}
  {error&&<p className="jp-error" role="alert">{error}</p>}
  {recorded?<div className="jp-success" role="status"><strong>{data.practice_mode?'Practice request recorded':'Attention request queued'}</strong><p>{data.practice_mode?'No parent message was sent.':'Review delivery status below. Queued and accepted do not confirm delivery.'}</p><button type="button" onClick={()=>{setRecorded(null);load()}}>Review another request</button></div>:review?<>
   <h3>Review before sending</h3><p><strong>To:</strong> {selected.map(c=>c.name).join(', ')}</p><p><strong>Channels:</strong> {channels.map(c=>channelNames[c]).join(' + ')}</p>
   <pre className="jp-attention-preview" aria-label="Outgoing parent message">{preview}</pre>
   {!includeReason&&<p className="jp-notice">The reason stays visible only to staff: {reason}</p>}
   <div className="jp-row"><button type="button" disabled={sending} onClick={()=>setReview(false)}>Back to edit</button><button className="jp-primary" type="button" disabled={sending||!!blockers.length} onClick={send}>{sending?'Recording request…':data.practice_mode?'Record practice request':'Send attention request'}</button></div>
  </>:<form onSubmit={e=>{e.preventDefault();if(!blockers.length){setReview(true);setError('')}}}>
   <fieldset><legend>Verified guardians</legend>{!data.contacts.length&&<p>No verified, authorized guardian is available. Ask the help desk to review this child’s contacts.</p>}{data.contacts.map(c=><label className="jp-check" key={c.id}><input type="checkbox" checked={contacts.includes(c.id)} onChange={()=>setContacts(toggle(contacts,c.id))}/><span><strong>{c.name}</strong><small>{c.relationship} · {c.phone||'Phone missing'} · {c.email||'Email missing'}</small></span></label>)}</fieldset>
   <label>Attention needed<select aria-label="Attention needed" value={reasonKey} onChange={e=>{setReasonKey(e.target.value);setNote('')}}>{data.reasons.map(r=><option value={r.key} key={r.key}>{r.label}</option>)}</select></label>
   <label>{includeReason?'Reason to include (optional override)':'Staff-only reason (optional override)'}<textarea aria-label="Attention reason" maxLength={300} value={note} onChange={e=>setNote(e.target.value)} placeholder={data.reasons.find(r=>r.key===reasonKey)?.text||'Type the reason'}/></label>
   <label className="jp-check"><input type="checkbox" checked={includeReason} onChange={e=>setIncludeReason(e.target.checked)}/>Include the reason in the parent’s message</label>
   <fieldset><legend>Send by</legend>{Object.entries(channelNames).map(([key,label])=><label className="jp-check" key={key}><input type="checkbox" checked={channels.includes(key)} disabled={key==='whatsapp'&&(!!customMessage||!approved.length)&&!channels.includes(key)} onChange={()=>setChannels(toggle(channels,key))}/>{label}{key==='whatsapp'&&!!customMessage&&<small>Custom messages use email and SMS</small>}{key==='whatsapp'&&!customMessage&&!approved.length&&<small>Awaiting approval of the {includeReason?'reason-inclusive':'default'} template</small>}</label>)}</fieldset>
   {channels.includes('whatsapp')&&<label>Approved WhatsApp template<select aria-label="WhatsApp attention template" value={selectedTemplate?.ref||''} onChange={e=>setTemplateChoice(e.target.value)}>{approved.map(t=><option value={t.ref} key={t.ref}>{t.name}</option>)}</select></label>}
   {!approved.length&&<p className="jp-muted">WhatsApp becomes available after the matching message template is approved.</p>}
   {channels.includes('whatsapp')&&!!approved.length&&<label>WhatsApp template<select aria-label="WhatsApp template" value={selectedTemplate?.ref||''} onChange={e=>setTemplateChoice(e.target.value)}>{approved.map(t=><option key={t.ref} value={t.ref}>{t.name}</option>)}</select></label>}
   <pre className="jp-attention-preview" aria-label="Parent message preview">{preview}</pre>
   <p className="jp-muted">The reason is private unless you choose to include it. This sends only this attention request; routine guardian updates keep their current setting.</p>
   {!!blockers.length&&<ul className="jp-warning">{[...new Set(blockers)].map(text=><li key={text}>{text}</li>)}</ul>}
   <button type="submit" className="jp-primary" disabled={!!blockers.length}>Review message</button>
  </form>}
  <JuniorHistoryList items={history.items} initialCursor={history.next_cursor} path={base} call={call} title="Previous parent attention requests" buttonLabel="Load older attention requests" renderItems={rows=><ol className="jp-history">{rows.map(r=><li key={r.id}><strong>{new Date(r.created_at+'Z').toLocaleString()}</strong><p>Staff reason: {r.reason} · {r.include_reason?'Included in message':'Kept private'}</p>{r.deliveries.map(d=><p key={d.id}>{channelNames[d.channel]} · {d.guardian_name} · {d.recipient} · <strong>{d.status.replaceAll('_',' ')}</strong>{d.error&&<> · {d.error}</>}</p>)}</li>)}</ol>}/>
  <button type="button" disabled={sending} onClick={load}>Refresh delivery status</button>
 </section>
}
