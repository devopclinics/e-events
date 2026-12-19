import {absoluteRange,splitStaff,resolveStaff} from './juniorScheduleCalendar.js'
export function eventClock(zone,now=Date.now()){
 let validZone=zone||'UTC';try{new Intl.DateTimeFormat('en-US',{timeZone:validZone})}catch{validZone='UTC'}
 const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:validZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(now)).map(x=>[x.type,x.value]))
 return {today:`${p.year}-${p.month}-${p.day}`,minutes:Number(p.hour)*60+Number(p.minute)+Number(p.second)/60}
}
export function liveAppliedCard(row,shifts,applied,people,now=Date.now()){
 return (row._sourceRows||[row]).some(source=>{const range=absoluteRange(source);return range&&shifts.some(s=>s.enabled&&!s.checked_out_at&&applied[source.row_id+':'+s.event_user_id]?.id===s.id&&splitStaff(source.staff).some(t=>resolveStaff(t,people)?.event_user_id===s.event_user_id)&&source.task===s.station&&(source.classroom||'')===(s.plan?.classroom||'')&&range.start*60000===Date.parse(s.starts_at)&&range.end*60000===Date.parse(s.ends_at)&&Date.parse(s.starts_at)<=now&&now<Date.parse(s.ends_at))})
}
