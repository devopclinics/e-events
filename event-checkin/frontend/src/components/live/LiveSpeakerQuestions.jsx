import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from '../../api'

export default function LiveSpeakerQuestions({eventId,shareCode='',canModerate=false,canAnswer=false,displayId='',transport,onChanged}){
 const [rows,setRows]=useState(null),[speakers,setSpeakers]=useState([]),[filter,setFilter]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[total,setTotal]=useState(0)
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
 return <section aria-label="Speaker and parent questions"><h2>Speaker & parent questions</h2><p className="lsw-note">Questions from GuestHub and the parent link. Anonymous unless a name is provided. Every question goes straight to its speaker queue. Choose a speaker to see all their questions.</p><p className="lsw-note">{total} total questions · {(rows||[]).filter(q=>q.status==='answered').length} answered in this view</p><label>Questions for<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="">All permitted speakers</option><option value="general">General questions</option>{derived.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>{error&&<p className="lsw-error" role="alert">{error}<button onClick={()=>load().catch(e=>setError(e.message))}>Retry</button></p>}{rows===null&&!error?<p role="status">Loading questions…</p>:!rows?.length?<div className="lsw-privacy">No questions in this queue yet. Parents can submit without registering for the event.</div>:rows.map(row=><article key={row.id} className="lsw-answer"><small>{row.speaker_name||'General questions'} · {row.anonymous?'ANONYMOUS':row.submitted_name||'NAME PROVIDED'} · {row.status==='answered'?'ANSWERED':'UNANSWERED'}</small><p>{row.body}</p>{(canAnswer||canModerate)&&<div className="lsw-actions">{canModerate&&<><button disabled={busy||!displayId} onClick={()=>action(row,'feature')}>Show on projector</button><button disabled={busy} onClick={()=>action(row,'hide')}>Hide from projector</button></>}<button disabled={busy} onClick={()=>action(row,row.status==='answered'?'new':'answered')}>{row.status==='answered'?'Mark unanswered':'Mark answered'}</button></div>}</article>)}{rows&&rows.length<total&&<button disabled={busy} onClick={async()=>{loaded.current+=200;setBusy(true);try{await load()}catch(e){setError(e.message)}finally{setBusy(false)}}}>Load more questions ({rows.length} of {total})</button>}</section>
}
