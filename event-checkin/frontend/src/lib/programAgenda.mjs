// Build a current/upcoming window from canonical, dated programme items.
export function programAgenda(sessions = [], assignedSessionId = '', now = Date.now()) {
  const normalized = sessions.map(session => ({
    ...session,
    start: Date.parse(session.starts_at || ''),
    end: Date.parse(session.ends_at || ''),
  })).filter(session => Number.isFinite(session.start))
    .sort((a, b) => a.start - b.start)
  if (!normalized.length) return []
  let startIndex = assignedSessionId ? normalized.findIndex(session => session.source_step_id === assignedSessionId) : -1
  if (startIndex < 0) startIndex = normalized.findIndex(session => session.start <= now && now < session.end)
  if (startIndex < 0) startIndex = normalized.findIndex(session => session.start > now)
  if (startIndex < 0) return []
  return normalized.slice(startIndex, startIndex + 3).map(session => {
    const options = { hour: 'numeric', minute: '2-digit', timeZone: session.timezone || 'UTC' }
    let time
    try { time = new Date(session.start).toLocaleTimeString([], options) }
    catch { time = new Date(session.start).toLocaleTimeString([], { ...options, timeZone: 'UTC' }) }
    return {
      time, title: session.title, description: session.description,
      speaker: session.speaker, room: session.room, category: session.category,
      starts_at: session.starts_at, ends_at: session.ends_at,
      live: session.start <= now && now < session.end,
      upcoming: session.start > now,
    }
  })
}

// A presentation window, with chronological neighbours retained around the focus.
export function programmeFocus(sessions = [], assignedSessionId = '', now = Date.now()) {
  const rows = sessions.filter(s => Number.isFinite(Date.parse(s.starts_at || '')))
    .slice().sort((a,b) => Date.parse(a.starts_at)-Date.parse(b.starts_at))
  if (!rows.length) return {previous:null,current:null,next:null,mode:'empty'}
  const format = session => {
    if (!session) return null
    const start = Date.parse(session.starts_at), end = Date.parse(session.ends_at)
    const opts = {hour:'numeric',minute:'2-digit',timeZone:session.timezone||'UTC'}
    let time
    try { time = new Date(start).toLocaleTimeString([],opts) }
    catch { time = new Date(start).toLocaleTimeString([],{...opts,timeZone:'UTC'}) }
    return {...session,time,live:start<=now&&now<end,upcoming:start>now,ended:Number.isFinite(end)&&end<=now}
  }
  let index = assignedSessionId ? rows.findIndex(s=>s.source_step_id===assignedSessionId) : -1
  let mode = index>=0 ? 'manual' : 'live'
  if (index<0) index=rows.findIndex(s=>Date.parse(s.starts_at)<=now&&now<Date.parse(s.ends_at))
  if (index<0) {
    const upcoming=rows.findIndex(s=>Date.parse(s.starts_at)>now)
    if (upcoming===0) {index=0;mode='before'}
    else if (upcoming>0) return {previous:format(rows[upcoming-1]),current:null,next:format(rows[upcoming]),mode:'gap'}
    else {index=rows.length-1;mode='complete'}
  }
  return {previous:format(rows[index-1]),current:format(rows[index]),next:format(rows[index+1]),mode}
}
