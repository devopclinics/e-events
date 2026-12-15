export function matchesOutingFilter(child,filter='all'){
 const q=child.outing_qualification
 if(filter==='all')return true
 if(!q)return false
 if(filter==='paid')return q.paid===true
 if(filter==='authorized')return q.roster_authorized===true
 if(filter==='not_listed')return q.state==='not_listed'
 return filter==='held'&&['payment_pending','payment_review','identity_review','outside_group','roster_hold','unavailable'].includes(q.state)
}
export function outingTone(q){return q?.state==='authorized'?'green':q?.state==='paid_ready'?'blue':q?.state==='not_listed'||q?.state==='closed'?'muted':'amber'}
