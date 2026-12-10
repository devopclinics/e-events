const label=value=>String(value||'').replaceAll('_',' ')
function stamp(value,timezone){if(!value)return 'Time not recorded';const s=String(value),date=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(s)?s:s+'Z');return Number.isNaN(date.getTime())?'Time not recorded':date.toLocaleString([],{timeZone:timezone||'UTC'})}
export default function JuniorMovementHistory({rows=[],childName,timezone,ncnmo=false}){
 return <ol className="jp-history">{(Array.isArray(rows)?rows:[]).map((m,i)=>{
  const correction=m.correction,hasEdit=correction&&typeof correction==='object'&&correction.before&&typeof correction.before==='object'&&correction.after&&typeof correction.after==='object'
  const imported=m.record_source==='roster_import'||(!hasEdit&&typeof correction?.source==='string'&&!!correction.participant_id)
  const before=typeof correction?.before?.name==='string'?correction.before.name:childName,after=typeof correction?.after?.name==='string'?correction.after.name:childName
  return <li key={m.id||i}><strong>{imported?'Registration details imported':m.action==='convention_checkin'&&ncnmo?'Platform check-in':label(m.action)}</strong> · {stamp(m.occurred_at,timezone)}{m.session_name&&<small>Session: {m.session_name}</small>}{m.programme_date&&<small>Programme day: {m.programme_date}</small>}<small>Recorded by {m.actor_name||'Staff'}</small>{hasEdit&&<p>{before} → {after}{typeof correction.reason==='string'&&correction.reason&&<> · {correction.reason}</>}</p>}<br/>{label(m.from_location)} → {label(m.to_location)}{m.adult_name&&<span> · {m.adult_name}</span>}{m.wristbands&&<small>Wristbands recorded: {Object.entries(m.wristbands).filter(([,issued])=>issued).map(([name])=>label(name)).join(' · ')||'None at this step'}</small>}</li>
 })}</ol>
}
