import {splitStaff,resolveStaff,dutyRole,interval,staffConflicts} from './juniorScheduleCalendar.js'
export const scheduleTime=n=>`${String(Math.floor(n/60)%24).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`
export function prepareEditor(row,people){const staff=[...new Set(splitStaff(row.staff).map(t=>resolveStaff(t,people)?.email||t))].join(';');const value={...row,staff},roles=editorRoles(value,people),leads=Object.values(roles).filter(x=>x==='lead').length,support=Object.values(roles).filter(x=>x==='support').length;return {...value,_roles:roles,...(row.classroom?{required_leads:row.required_leads??String(leads),required_support:row.required_support??String(Math.max(support,(Number(row.required_staff)||1)-leads))}:{})}}
export function editorRoles(row,people){return Object.fromEntries(splitStaff(row.staff).map(t=>[t,dutyRole(row,resolveStaff(t,people))]))}
export function toggleEditorPerson(editor,token,role,people){
 const roles=editor._roles||editorRoles(editor,people),next={...roles}
 if(next[token]===role)delete next[token];else next[token]=role
 return {...editor,_roles:next,staff:Object.keys(next).join(';'),required_staff:String(Math.max(Number(editor.required_staff)||1,Object.keys(next).length)),...(role==='lead'?{required_leads:String(Math.max(Number(editor.required_leads)||0,Object.values(next).filter(r=>r==='lead').length))}:role==='support'?{required_support:String(Math.max(Number(editor.required_support)||0,Object.values(next).filter(r=>r==='support').length))}:{})}
}
export function editorRows(editor,people,newId=()=>crypto.randomUUID()){
 const {_new,_roles,_moveFrom,_defaultRole,...base}=editor,roles=_roles||editorRoles(base,people),buckets={lead:[],support:[],task:[],floater:[]}
 for(const token of splitStaff(base.staff)){const p=resolveStaff(token,people),chosen=roles[token]||dutyRole(base,p),role=base.classroom&&['task','floater'].includes(chosen)?(p?.staff_type==='teacher'?'lead':'support'):chosen;if(role==='lead'&&base.classroom&&p&&p.staff_type!=='teacher')return {error:`${p.name} is not listed as a teacher. Choose Support or update their staff profile first.`};(buckets[role]||buckets.task).push(token)}
 const hasRoles=Boolean(base.classroom||buckets.lead.length||buckets.support.length||Number(base.required_leads)||Number(base.required_support))
 let targets={}
 if(hasRoles){targets={lead:Math.max(Number(base.required_leads)||0,buckets.lead.length),support:Math.max(Number(base.required_support)||0,buckets.support.length),task:buckets.task.length,floater:buckets.floater.length};const total=Object.values(targets).reduce((a,b)=>a+b,0);targets.support+=Math.max(0,(Number(base.required_staff)||1)-total)}
 else {targets={task:buckets.task.length,floater:buckets.floater.length};const role=base.duty_role==='floater'?'floater':'task';targets[role]+=Math.max(0,(Number(base.required_staff)||1)-targets.task-targets.floater)}
 const entries=Object.entries(targets).filter(([,n])=>n>0),matching=entries.findIndex(([role])=>role===base.duty_role&&buckets[role].length),preferred=matching>=0?matching:entries.findIndex(([role])=>buckets[role].length)
 if(preferred>0)entries.unshift(...entries.splice(preferred,1))
 return {rows:entries.map(([role,count],i)=>({...base,row_id:i?newId():base.row_id,staff:buckets[role].join(';'),duty_role:role,required_staff:String(count),required_leads:hasRoles?(role==='lead'?String(count):'0'):'',required_support:hasRoles?(role==='support'?String(count):'0'):''}))}
}
export function resizeScheduleRow(rows,row,edge,delta,people,newId=()=>crypto.randomUUID()){
 const range=interval(row);if(!range)return {error:'Set a valid shift time before resizing.'}
 const snapped=Math.round(delta/15)*15,a=edge==='start'?range.start+snapped:range.start,b=edge==='end'?range.end+snapped:range.end
 if(a<0||a>=1440||b-a<15||b-a>960)return {error:'Keep the shift between 15 minutes and 16 hours. Use the editor to change its date.'}
 const sources=row._sourceRows||[row],ids=new Set(sources.map(r=>r.row_id)),changed=[]
 const next=rows.flatMap(r=>{if(!ids.has(r.row_id))return [r];const t=interval(r);let candidate={...r};if(edge==='start'&&t.start===range.start)candidate.start=scheduleTime(a);if(edge==='end'&&t.end===range.end)candidate.end=scheduleTime(b);if(interval(candidate).end-interval(candidate).start>960)return [r]
  if(row._person){const token=splitStaff(r.staff).find(t=>resolveStaff(t,people)?.event_user_id===row._person.event_user_id);if(!token)return [r];const others=splitStaff(r.staff).filter(t=>t!==token),needed=Number(r.required_staff)||splitStaff(r.staff).length
   if(others.length||needed>1){const role=dutyRole(r,row._person),remaining={...r,staff:others.join(';'),required_staff:String(Math.max(1,needed-1))};if(r.required_leads!==''&&r.required_leads!==undefined)remaining.required_leads=String(Math.max(0,Number(r.required_leads)-(role==='lead'?1:0)));if(r.required_support!==''&&r.required_support!==undefined)remaining.required_support=String(Math.max(0,Number(r.required_support)-(role==='support'?1:0)));candidate={...candidate,row_id:newId(),staff:token,required_staff:'1',duty_role:role,required_leads:r.classroom?(role==='lead'?'1':'0'):'',required_support:r.classroom?(role==='support'?'1':'0'):''};changed.push(candidate);return [remaining,candidate]}
  }
  changed.push(candidate);return [candidate]})
 if(changed.some(r=>{const t=interval(r);return edge==='start'&&a>=t.end||edge==='end'&&b<=t.start}))return {error:'This card contains consecutive shifts. Edit the original shift to shorten it past an internal handover.'}
 // Do not let clock wrapping turn an invalid boundary into an overnight shift.
 if(sources.some(r=>edge==='start'&&interval(r).start===range.start&&a>=interval(r).end||edge==='end'&&interval(r).end===range.end&&b<=interval(r).start))return {error:'Keep at least 15 minutes in each original shift.'}
 for(const candidate of changed)for(const token of splitStaff(candidate.staff)){const p=resolveStaff(token,people);if(p&&staffConflicts(p,candidate,next,people).length)return {error:`${p.name} has an overlapping assignment. Choose another time.`}}
 return {rows:next,changed}
}

export function deleteScheduleCard(rows,row,people){
 const ids=new Set((row._sourceRows||[row]).map(r=>r.row_id))
 if(!row._person)return rows.filter(r=>!ids.has(r.row_id))
 return rows.flatMap(r=>{if(!ids.has(r.row_id))return [r];const tokens=splitStaff(r.staff),removed=tokens.filter(t=>resolveStaff(t,people)?.event_user_id===row._person.event_user_id);if(!removed.length)return [r];const others=tokens.filter(t=>!removed.includes(t)),needed=Number(r.required_staff)||tokens.length;if(!others.length&&needed<=1)return []
  const role=dutyRole(r,row._person),remaining={...r,staff:others.join(';'),required_staff:String(Math.max(others.length,needed-1))}
  if(r.required_leads!==''&&r.required_leads!==undefined)remaining.required_leads=String(Math.max(0,Number(r.required_leads)-(role==='lead'?1:0)))
  if(r.required_support!==''&&r.required_support!==undefined)remaining.required_support=String(Math.max(0,Number(r.required_support)-(role==='support'?1:0)))
  return [remaining]
 })
}
