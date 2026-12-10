export const inClassroomNow=child=>child.location==='classroom'&&!!child.started_today&&!child.prior_day_unresolved
export function classroomCounts(children=[],configured=[]){
 const rooms=[...new Set([...configured,...children.map(c=>c.classroom).filter(Boolean)])]
 if(children.some(c=>!c.classroom))rooms.push('')
 return rooms.map(room=>{const assigned=children.filter(c=>(c.classroom||'')===room);return{room,label:room||'Unassigned classroom',assigned:assigned.length,present:assigned.filter(inClassroomNow).length,away:assigned.filter(c=>c.started_today&&!c.prior_day_unresolved&&['clinic','other','outing'].includes(c.location)).length,previousOpen:assigned.filter(c=>c.prior_day_unresolved).length}})
}
