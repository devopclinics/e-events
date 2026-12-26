import {useRef,useState} from 'react'
import './JuniorOutingPaymentReview.css'
export function outingConfirmationDraft(child,q){return {channels:['sms'],subject:'JP outing payment confirmed',body:`Dear {{parent_name}}, payment for {{child_name}} (${child.reference||'JP participant'}) has been confirmed and their place on ${q.outing_name||'the JP Outing'}${q.outing_date?' ('+q.outing_date+')':''} is approved. JP staff will record departure and return separately. Thank you.`}}
export default function JuniorOutingPaymentReview({call,child,qualification:q,canConfirm=false,onApproved,onMessage,disabled=false}){
 const [opened,setOpened]=useState(false),[review,setReview]=useState(null),[note,setNote]=useState(''),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const active=useRef(false),attempt=useRef(null)
 async function load(){setBusy(true);setError('');try{setReview(await call('/outing-source/children/'+child.id+'/confirmation'))}catch(e){setError(e.message)}finally{setBusy(false)}}
 async function begin(){setOpened(true);setReview(null);setNote('');setConfirmed(false);attempt.current=null;await load()}
 async function approve(e){e.preventDefault();if(active.current||disabled||!confirmed||!note.trim()||!review?.can_confirm)return;active.current=true;setBusy(true);setError('')
  const payload={child_id:child.id,fingerprint:review.fingerprint,payment_confirmed:true,note:note.trim()},signature=JSON.stringify(payload)
  if(!attempt.current||attempt.current.signature!==signature)attempt.current={signature,request_id:crypto.randomUUID()}
  try{await call('/outing-source/confirm-child','POST',{...payload,request_id:attempt.current.request_id});setNotice('Payment confirmed and outing approved. No message or departure recorded.');setOpened(false);attempt.current=null;await onApproved?.()}
  catch(e){setError(e.message)}finally{active.current=false;setBusy(false)}
 }
 if(!q?.outing_id)return null
 return <div className="jp-outing-payment-review">{notice&&<p role="status">{notice}</p>}
 {!q.roster_authorized&&canConfirm&&!opened&&<button type="button" disabled={disabled||busy} onClick={begin}>Review &amp; confirm payment</button>}
 {q.roster_authorized&&onMessage&&<button type="button" disabled={disabled||busy} onClick={()=>onMessage(outingConfirmationDraft(child,q))}>Prepare outing confirmation message</button>}
 {opened&&<form onSubmit={approve} aria-label="Confirm outing payment"><div className="jp-outing-review-heading"><strong>Confirm payment for {child.name}</strong><button type="button" disabled={busy} onClick={()=>setOpened(false)}>Cancel</button></div>
 {error&&<p role="alert" className="jp-error">{error}</p>}{!review?<p role="status">{busy?'Loading current outing entry…':'Unable to load the entry.'}</p>:<><p>{review.reference} · {review.outing_name} · {review.outing_date}</p><p>Sheet payment status: <strong>{review.source_payment_status||'Not listed'}</strong></p><p>This saves an administrator’s payment review in JP and approves only this child. The source sheet is unchanged. A later conflicting source change requires review.</p>
 {!review.can_confirm&&<p role="alert" className="jp-warning">{review.blocked_reason}</p>}
 <label>Payment review note<textarea required maxLength={500} value={note} disabled={busy||disabled} onChange={e=>{setNote(e.target.value);attempt.current=null}} placeholder="For example: payment receipt reviewed"/></label><label className="jp-check"><input type="checkbox" required checked={confirmed} disabled={busy||disabled} onChange={e=>setConfirmed(e.target.checked)}/>I verified payment and approve this child for this outing.</label>
 <div className="jp-outing-review-actions"><button type="button" disabled={busy||disabled} onClick={()=>{attempt.current=null;setConfirmed(false);load()}}>Refresh details</button><button type="submit" className="jp-primary" disabled={busy||disabled||!review.can_confirm||!confirmed||!note.trim()}>{busy?'Saving…':'Confirm payment & approve outing'}</button></div><small>No guardian message or physical departure is recorded by this action. After approval, use “Prepare outing confirmation message” to review recipients and send.</small></>}
 {!review&&!busy&&<button type="button" onClick={load}>Try again</button>}</form>}</div>
}
