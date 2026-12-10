export function volunteerSummary(shifts=[],timezone='UTC',now=new Date()){
 const day=value=>new Date(value).toLocaleDateString('en-CA',{timeZone:timezone})
 const onDuty=shifts.filter(s=>s.enabled&&s.checked_in_at&&!s.checked_out_at)
 return {onDuty:new Set(onDuty.map(s=>s.event_user_id||s.user_id||s.id)).size,upcoming:shifts.filter(s=>s.enabled&&!s.checked_in_at&&!s.checked_out_at&&new Date(s.ends_at)>now).length,finished:shifts.filter(s=>s.checked_out_at&&day(s.checked_out_at)===day(now)).length,active:onDuty}
}
