export function groupGuardianUpdates(notices) {
  const groups = new Map()
  for (const notice of notices) {
    const key = notice.attention_request_id ? 'attention:'+notice.attention_request_id : notice.movement_id ? 'movement:'+notice.movement_id : 'notice:'+notice.id
    if (!groups.has(key)) groups.set(key, {id:key, created_at:notice.created_at, body:notice.body, attention:!!notice.attention_request_id, deliveries:[]})
    const group=groups.get(key)
    group.deliveries.push(notice)
    if (notice.created_at>group.created_at) group.created_at=notice.created_at
  }
  return [...groups.values()].sort((a,b)=>b.created_at.localeCompare(a.created_at))
}
export function isMessageToday(value, timezone, now=new Date()) {
  const day = date => new Intl.DateTimeFormat('en-CA',{timeZone:timezone||'UTC',year:'numeric',month:'2-digit',day:'2-digit'}).format(date)
  const parsed=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value)?value:value+'Z')
  return !Number.isNaN(parsed.getTime()) && day(parsed)===day(now)
}
