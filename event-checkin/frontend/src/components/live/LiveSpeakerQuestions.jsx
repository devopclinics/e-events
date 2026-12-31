import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from '../../api'

export default function LiveSpeakerQuestions({eventId,shareCode='',canModerate=false,displayId='',transport,onChanged}){
 const [rows,setRows]=useState(null),[speakers,setSpeakers]=useState([]),[filter,setFilter]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const generation=useRef(0),pending=useRef(false)
 const load=useCallback(async()=>{const seq=++generation.current;const data=shareCode?await api.liveSharedSpeakerQuestions(shareCode,filter):await api.listSpeakerQuestions(eventId,{speaker_id:filter==='general'?'any':filter,limit:200});if(seq===generation.current)setRows(data.items)},[eventId,shareCode,filter])
 useEffect(()=>{load().catch(e=>setError(e.message));const timer=setInterval(()=>{if(!document.hidden&&!pending.current)load().catch(e=>setError(e.message))},10000);return()=>{clearInterval(timer);generation.current++}},[load])
 useEffect(()=>{if(!shareCode)api.listSpeakers(eventId).then(rows=>setSpeakers(rows.filter(s=>!/moderator|facilitator/i.test(s.title||'')))).catch(()=>{})},[eventId,shareCode])
 async function action(row,kind){if(pending.current)return;pending.current=true;setBusy(true);setError('');try{
  if(kind==='feature'||kind==='hide'){
   const verb=kind==='feature'?'show':'hide';const proof=shareCode?await api.liveSharedQuestionDisplayToken(shareCode,row.id,verb):await api.liveQuestionDisplayToken(eventId,row.id,verb)
   await transport.speakerDisplay({token:proof.token,display_id:displayId||null})
  }else if(shareCode)await api.liveSharedSpeakerQuestionReview(shareCode,row.id,kind)
  else await api.reviewSpeakerQuestion(eventId,row.id,{status:kind})
  await load();onChanged?.(kind==='feature'?'Reviewed question shown on the selected projector.':kind==='hide'?'Question removed from any projector showing it.':'Speaker question status saved.')
 }catch(e){setError(e.message)}finally{pending.current=false;setBusy(false)}}
 const derived=speakers.length?speakers:[...new Map((rows||[]).filter(q=>q.speaker_id).map(q=>[q.speaker_id,{id:q.speaker_id,name:q.speaker_name}])).values()]
 return <section aria-label="Speaker and parent questions"><h2>Speaker & parent questions</h2><p className="lsw-note">Questions from GuestHub and the parent link. Anonymous unless a name is provided. Choose a speaker to read their queue.</p><label>Questions for<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="">All permitted speakers</option><option value="general">General questions</option>{derived.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>{error&&<p className="lsw-error" role="alert">{error}<button onClick={()=>load().catch(e=>setError(e.message))}>Retry</button></p>}{rows===null&&!error?<p role="status">Loading questions…</p>:!rows?.length?<div className="lsw-privacy">No questions in this queue yet. Parents can submit without registering for the event.</div>:rows.map(row=><article key={row.id} className="lsw-answer"><small>{row.speaker_name||'General questions'} · {row.anonymous?'ANONYMOUS':row.submitted_name||'NAME PROVIDED'} · {row.status}</small><p>{row.body}</p>{canModerate&&<div className="lsw-actions"><button disabled={busy||row.status!=='new'} onClick={()=>action(row,'reviewed')}>Mark reviewed</button><button disabled={busy||!displayId||row.status==='new'} onClick={()=>action(row,'feature')}>Feature on projector</button><button disabled={busy} onClick={()=>action(row,'hide')}>Hide from projector</button><button disabled={busy||row.status==='answered'} onClick={()=>action(row,'answered')}>Mark answered</button></div>}</article>)}</section>
}
