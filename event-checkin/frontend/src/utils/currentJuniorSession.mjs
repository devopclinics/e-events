// Session timestamps include the event's UTC offset. Never infer a future,
// ended, unpublished or ambiguous session from its position in the list.
export function currentJuniorSession(programme,today,groupKeys=[],now=Date.now()){
 if(!programme?.session_recording_available||!today)return ''
 const matches=(programme.sessions||[]).filter(session=>{
  const start=Date.parse(session.starts_at),end=Date.parse(session.ends_at)
  return session.date===today&&Number.isFinite(start)&&Number.isFinite(end)&&start<=now&&now<end&&groupKeys.every(key=>(session.groups||[]).includes(key))
 })
 return matches.length===1?matches[0].id:''
}
