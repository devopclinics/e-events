import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from '../../api'

export default function LiveSpeakerQuestions({eventId,shareCode='',canModerate=false,canAnswer=false,displayId='',transport,onChanged}){
 const [rows,setRows]=useState(null),[speakers,setSpeakers]=useState([]),[filter,setFilter]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[total,setTotal]=useState(0),[search,setSearch]=useState(''),[status,setStatus]=useState('all')
 const generation=useRef(0),pending=useRef(false),loaded=useRef(200)
 const load=useCallback(async()=>{
  const seq=++generation.current;let rows=[],count=0
  for(let offset=0;offset<loaded.current;offset+=200){
   const data=shareCode?await api.liveSharedSpeakerQuestions(shareCode,filter,offset):await api.listSpeakerQuestions(eventId,{speaker_id:filter==='general'?'any':filter,limit:200,offset,oldest_first:true})
   rows.push(...data.items);count=data.total;if(offset+200>=count)break
  }
  if(seq===generation.current){setRows([...new Map(rows.map(r=>[r.id,r])).values()].sort((a,b)=>new Date(a.created_at)-new Date(b.created_at)));setTotal(count)}
 },[eventId,shareCode,filter])
 useEffect(()=>{loaded.current=200;setRows(null);load().catch(e=>setError(e.message));const timer=setInterval(()=>{if(!document.hidden&&!pending.current)load().catch(e=>setError(e.message))},10000);return()=>{clearInterval(timer);generation.current++}},[load])
 useEffect(()=>{if(!shareCode)api.listSpeakers(eventId).then(rows=>setSpeakers(rows.filter(s=>!/moderator|facilitator/i.test(s.title||'')))).catch(()=>{})},[eventId,shareCode])
 async function action(row,kind){if(pending.current)return;pending.current=true;setBusy(true);setError('');try{
  if(kind==='feature'||kind==='hide'){
   const verb=kind==='feature'?'show':'hide';const proof=shareCode?await api.liveSharedQuestionDisplayToken(shareCode,row.id,verb):await api.liveQuestionDisplayToken(eventId,row.id,verb)
   await transport.speakerDisplay({token:proof.token,display_id:displayId||null})
  }else if(shareCode)await api.liveSharedSpeakerQuestionReview(shareCode,row.id,kind)
  else await api.reviewSpeakerQuestion(eventId,row.id,{status:kind})
  await load();onChanged?.(kind==='feature'?'Question shown on the selected projector.':kind==='hide'?'Question removed from any projector showing it.':'Speaker question status saved.')
 }catch(e){setError(e.message)}finally{pending.current=false;setBusy(false)}}
 const derived=speakers.length?speakers:[...new Map((rows||[]).filter(q=>q.speaker_id).map(q=>[q.speaker_id,{id:q.speaker_id,name:q.speaker_name}])).values()]
 const visible=(rows||[]).filter(row=>(status==='all'||(status==='answered')===(row.status==='answered'))&&(!search.trim()||[row.body,row.speaker_name,row.recipient_type==='participants'?'Participants':row.recipient_type==='event_team'?'Event team':'All speakers',row.submitted_name].filter(Boolean).join(' ').toLowerCase().includes(search.trim().toLowerCase())))
 const answered=(rows||[]).filter(row=>row.status==='answered').length
 return <section className="lsw-speaker-desk" aria-label="Speaker and parent questions">
  <div className="lsw-section-heading"><h2>Speaker & parent questions</h2><span>{total} received</span></div>
  <div className="lsw-question-filters">
   <label>Find a question<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search questions or names…"/></label>
   <label>Questions for<select aria-label="Questions for" value={filter} onChange={e=>setFilter(e.target.value)}><option value="">All recipients permitted by this link</option><option value="general">All speakers · no specific speaker</option>{canModerate&&<><option value="participants">Participants</option><option value="event_team">Event team</option></>}{derived.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
  </div>
  <div className="lsw-status-filters" aria-label="Question status">{[['all','All questions',rows?.length||0],['unanswered','Unanswered',(rows?.length||0)-answered],['answered','Answered',answered]].map(([key,label,count])=><button key={key} aria-pressed={status===key} onClick={()=>setStatus(key)}>{label} · {count}</button>)}</div>
  {canModerate&&!displayId&&<p className="lsw-privacy">Choose a target display in the screen preview to enable Show on projector.</p>}
  {error&&<p className="lsw-error" role="alert">{error}<button onClick={()=>load().catch(e=>setError(e.message))}>Retry</button></p>}
  {rows===null&&!error?<p role="status">Loading questions…</p>:!rows?.length?<div className="lsw-privacy">No questions yet. Questions from the parent link appear here automatically.</div>:!visible.length?<p className="lsw-privacy">No questions match this search and status. Try All questions or clear your search.</p>:visible.map(row=><article key={row.id} className="lsw-answer lsw-question-card">
   <div className="lsw-question-meta"><b>{row.speaker_name||(row.recipient_type==='participants'?'Participants':row.recipient_type==='event_team'?'Event team':'All speakers')}</b><span className={row.status==='answered'?'lsw-answered':'lsw-unanswered'}>{row.status==='answered'?'Answered':'Unanswered'}</span></div>
   <p>{row.body}</p><small>{row.anonymous?'Anonymous':row.submitted_name||'Name provided'}</small>
   {(canAnswer||canModerate)&&<div className="lsw-actions">{canModerate&&<button className="primary" disabled={busy||!displayId} onClick={()=>action(row,'feature')}>Show on projector</button>}<button disabled={busy} onClick={()=>action(row,row.status==='answered'?'new':'answered')}>{row.status==='answered'?'Mark unanswered':'Mark answered'}</button>{canModerate&&<button className="lsw-hide-question" disabled={busy} onClick={()=>action(row,'hide')}>Hide from projector</button>}</div>}
  </article>)}
  {rows&&rows.length<total&&<button disabled={busy} onClick={async()=>{loaded.current+=200;setBusy(true);try{await load()}catch(e){setError(e.message)}finally{setBusy(false)}}}>Load more questions ({rows.length} of {total})</button>}
  <p className="lsw-note">Oldest questions first. {rows&&rows.length<total?'Search and counts cover loaded questions; load more to include the rest. ':''}Showing a question changes the screen. Marking it answered only updates this queue.</p>
 </section>
}
