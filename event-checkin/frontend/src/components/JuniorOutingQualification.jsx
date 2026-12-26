import {useEffect,useState} from 'react'
import {outingTone} from './juniorOutingQualification.mjs'
import './JuniorOutingQualification.css'
import JuniorOutingPaymentReview from './JuniorOutingPaymentReview'
export default function JuniorOutingQualification({qualification,detail=false,call,childId,child,canConfirm=false,onApproved,onMessage,disabled=false}){
 const[q,setQ]=useState(qualification)
 useEffect(()=>setQ(qualification),[qualification])
 useEffect(()=>{if(!detail||!call||!childId||!qualification)return;let active=true;const timer=setInterval(async()=>{try{const data=await call('/children/'+childId+'/outing-qualification');if(active)setQ(data.qualification)}catch{if(active)setQ(previous=>previous?{...previous,state:'unavailable',paid:false,roster_authorized:false,label:'Outing · refresh needed',reason:'Unable to confirm the latest outing status. Refresh this child record or ask an administrator.'}:null)}},30000);return()=>{active=false;clearInterval(timer)}},[detail,call,childId,!!qualification])
 if(!q)return null
 const badge=<span className={'jp-outing-qualification jp-outing-tone-'+outingTone(q)}><span aria-hidden="true"/>{q.label}</span>
 if(!detail)return badge
 return <section className="jp-outing-detail" aria-label="Outing qualification"><div><strong>Outing qualification</strong>{badge}</div><p>{q.reason}</p>{q.outing_name&&<small>{q.outing_name}{q.outing_date?' · '+q.outing_date:''}</small>}{q.last_checked_at&&<small>Sheet checked: {new Date(q.last_checked_at.endsWith('Z')?q.last_checked_at:q.last_checked_at+'Z').toLocaleString()}</small>}{child&&call&&(canConfirm||onMessage)&&<JuniorOutingPaymentReview call={call} child={child} qualification={q} canConfirm={canConfirm} onApproved={onApproved} onMessage={onMessage} disabled={disabled}/>}</section>
}
