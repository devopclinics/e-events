import { useEffect, useRef, useState } from 'react';
import { api } from '../api';

export default function SpeakerQuestionInbox({eventId,speakers=[]}) {
 const [rows,setRows]=useState([]),[total,setTotal]=useState(0),[status,setStatus]=useState(''),[speaker,setSpeaker]=useState(''),[search,setSearch]=useState('');
 const [busy,setBusy]=useState(false),[saving,setSaving]=useState(''),[error,setError]=useState(''),[refresh,setRefresh]=useState(0);
 const generation=useRef(0);
 async function load(offset=0){
  const version=++generation.current;setBusy(true);setError('');
  try{const data=await api.listSpeakerQuestions(eventId,{status,speaker_id:speaker,search,offset});if(version===generation.current){setRows(old=>offset?[...old,...data.items]:data.items);setTotal(data.total)}}catch(e){if(version===generation.current)setError(e.message||'Questions could not load.')}finally{if(version===generation.current)setBusy(false)}
 }
 useEffect(()=>{setRows([]);setTotal(0);const timer=setTimeout(()=>load(),250);return()=>{clearTimeout(timer);generation.current++}},[eventId,status,speaker,search,refresh]);
 async function update(row,value){setSaving(row.id);setError('');try{await api.reviewSpeakerQuestion(eventId,row.id,{status:value});setRefresh(n=>n+1)}catch(e){setError(e.message||'Status could not be saved.')}finally{setSaving('')}}
 return <section className="rr-panel" aria-label="Audience questions"><div className="rd-panel-head"><div><h3>Audience questions</h3><p>{total} question{total===1?'':'s'} · Private organising-team inbox</p></div><button className="rr-btn secondary" onClick={()=>setRefresh(n=>n+1)} disabled={busy}>Refresh questions</button></div>
  <div className="rd-panel-body"><div className="speaker-question-filters">
   <label>Search questions<input className="rd-field" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search question text" maxLength={200}/></label>
   <label>Speaker<select className="rd-field" value={speaker} onChange={e=>setSpeaker(e.target.value)}><option value="">All speakers</option><option value="any">Any speaker</option>{speakers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
   <label>Review status<select className="rd-field" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option><option value="new">New</option><option value="reviewed">Reviewed</option><option value="answered">Answered</option></select></label>
  </div>
  {error&&<p role="alert">{error} <button className="rr-link-btn" onClick={()=>setRefresh(n=>n+1)}>Retry</button></p>}
  {busy&&!rows.length&&<p role="status">Loading questions…</p>}
  {!busy&&!error&&!rows.length&&<p>No questions match this view. Guests can submit from Speakers or Help & Contact in their GuestHub.</p>}
  {rows.map(row=><article className="speaker-inbox-question" key={row.id}><div className="speaker-inbox-meta"><strong>{row.speaker_name||'Any speaker'}</strong><span>{row.anonymous?'Anonymous':row.submitted_name||'Guest'}</span><time dateTime={row.created_at}>{new Date(row.created_at.endsWith('Z')?row.created_at:row.created_at+'Z').toLocaleString()}</time></div><p>{row.body}</p><label>Question status<select className="rd-field" value={row.status} disabled={saving===row.id} onChange={e=>update(row,e.target.value)}><option value="new">New</option><option value="reviewed">Reviewed</option><option value="answered">Answered</option></select></label></article>)}
  {rows.length<total&&<button className="rr-btn secondary" onClick={()=>load(rows.length)} disabled={busy}>{busy?'Loading…':'Load more questions'}</button>}
  </div></section>;
}
