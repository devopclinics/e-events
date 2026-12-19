import {absoluteRange} from './juniorScheduleCalendar.js'
export function agendaRows(rows,zone='UTC',draft=false){
 const date=v=>new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(v)
 const time=v=>new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'numeric',minute:'2-digit'}).format(v)
 return rows.map(r=>{const span=draft?absoluteRange(r):null,a=new Date(draft?span?.start*60000:r.starts_at||r.start),b=new Date(draft?span?.end*60000:r.ends_at||r.end),valid=Number.isFinite(a.getTime())&&Number.isFinite(b.getTime());return {id:r.id||r.row_id,day:valid?date(a):r.date||'Needs date',sort:valid?a.getTime():Infinity,time:valid?time(a)+' – '+time(b)+(date(a)!==date(b)?' ('+date(b)+')':''):r.start+' – '+r.end,task:draft?r.task:r.plan?.task||r.station||r.task||'Shift',room:draft?r.classroom:r.plan?.classroom||r.classroom||r.room||'No room'}}).sort((a,b)=>a.sort-b.sort||a.day.localeCompare(b.day))
}
export function agendaGroups(rows){return [...rows.reduce((map,r)=>map.set(r.day,[...(map.get(r.day)||[]),r]),new Map())]}
