import {useEffect,useRef,useState} from 'react'
import {useParams} from 'react-router-dom'
import {api} from '../api'
import './AttendanceCancellationPage.css'

export default function AttendanceCancellationPage(){
 const {cancelCode}=useParams()
 const [info,setInfo]=useState(null),[phone,setPhone]=useState(''),[booking,setBooking]=useState(null)
 const [stage,setStage]=useState('phone'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[retry,setRetry]=useState(0)
 const pending=useRef(false)
 useEffect(()=>{let active=true;setInfo(null);setBooking(null);setPhone('');setStage('phone');setError('');api.attendanceCancellationInfo(cancelCode).then(data=>{if(active)setInfo(data)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[cancelCode,retry])
 async function lookup(e){e.preventDefault();if(pending.current)return;pending.current=true;setBusy(true);setError('');try{const data=await api.attendanceCancellationLookup(cancelCode,phone.trim());setBooking(data);setStage(data.already_declined?'cancelled':'confirm')}catch(e){setError(e.message)}finally{pending.current=false;setBusy(false)}}
 async function cancel(){if(pending.current)return;pending.current=true;setBusy(true);setError('');try{const data=await api.attendanceCancellationConfirm(cancelCode,phone.trim());setBooking(data);setStage('cancelled')}catch(e){setError(e.message)}finally{pending.current=false;setBusy(false)}}
 function back(){setStage('phone');setBooking(null);setError('')}
 return <main className="attendance-cancel"><div className="ac-wrap">
  <header className="ac-brand"><span aria-hidden="true">f.</span><b>festio <em>guest services</em></b></header>
  <section className="ac-card"><p className="ac-event">{info?.event_name||'Your event'}</p>
   <h1>{stage==='cancelled'?'Thank you for letting us know.':stage==='kept'?'No changes made.':'Can’t make it anymore?'}</h1>
   <p className="ac-intro">{stage==='phone'?'Release your confirmed place if your plans have changed.':stage==='confirm'?'Check the name below before confirming your choice.':stage==='kept'?'You haven’t cancelled your place.':'Your registration is marked as no longer attending.'}</p>
   {error&&<p className="ac-error" role="alert">{error}</p>}
   {!info&&!error&&<p role="status">Opening your personal link…</p>}
   {!info&&error&&<button type="button" className="ac-secondary" onClick={()=>setRetry(v=>v+1)}>Try again</button>}
   {info&&stage==='phone'&&<form onSubmit={lookup}><label htmlFor="attendance-phone">Phone number used to register</label><input id="attendance-phone" type="tel" inputMode="tel" autoComplete="tel" maxLength={40} value={phone} onChange={e=>setPhone(e.target.value)} disabled={busy} required placeholder="e.g. (832) 555-0100"/><p className="ac-note">Include your country code for a number outside the US or Canada.</p><button type="submit" className="ac-primary" disabled={busy||!phone.trim()}>{busy?'Checking…':'Find my registration'}</button><p className="ac-note">This personal link can only access the registration it was sent for.</p></form>}
   {info&&stage==='confirm'&&booking&&<><div className="ac-booking"><small>YOUR REGISTRATION</small><h2>{booking.guest_name}</h2><span>{booking.can_cancel?'Confirmed place':booking.already_declined?'Not attending':'Contact the organizer'}</span></div>{booking.message&&<p className="ac-error">{booking.message}</p>}{booking.can_cancel&&<><p className="ac-note">Confirming will release this place and cancel its admission pass. Your registration record will be kept.</p><button type="button" className="ac-primary" disabled={busy} onClick={cancel}>{busy?'Updating…':"Confirm I’m no longer coming"}</button></>}<button type="button" className="ac-secondary" disabled={busy} onClick={()=>{setStage('kept');setError('')}}>Keep my place</button><button type="button" className="ac-link" disabled={busy} onClick={back}>Use a different phone number</button></>}
   {info&&stage==='cancelled'&&<div className="ac-receipt" role="status"><span aria-hidden="true">✓</span><h2>{booking?.guest_name}</h2><p>Your place has been released. If your plans change again, please contact the organizer.</p></div>}
   {info&&stage==='kept'&&<p className="ac-note">You can close this page. If you need to release your place later, use your personal link again.</p>}
  </section><footer>This changes attendance for this event. It does not unsubscribe you from text messages.</footer>
 </div></main>
}
