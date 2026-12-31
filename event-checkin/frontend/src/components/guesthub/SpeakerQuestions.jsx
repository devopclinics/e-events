import { useEffect, useRef, useState } from 'react';
import { api } from '../../api';

export default function SpeakerQuestions({ event, token, previewMock=false, offline=false, guestName='' }) {
  const [open,setOpen]=useState(false),[speakers,setSpeakers]=useState([]),[loadError,setLoadError]=useState('');
  const [speaker,setSpeaker]=useState(''),[body,setBody]=useState(''),[anonymous,setAnonymous]=useState(true);
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[sent,setSent]=useState(false);
  const requestId=useRef(null),sending=useRef(false);
  useEffect(()=>{if(!open||previewMock)return;let current=true;setLoadError('');api.getSpeakerPage(event.speaker_token).then(data=>{if(current)setSpeakers(data.speakers||[])}).catch(()=>{if(current)setLoadError('Speaker names could not load. You can still choose Any speaker.')});return()=>{current=false}},[open,event.speaker_token,previewMock]);
  const anonymousOnly=!!event.setup_preferences?.speaker_questions_anonymous_only;
  if(!event.speaker_enabled)return null;
  async function submit(e){
    e.preventDefault();if(sending.current||!body.trim())return;
    sending.current=true;setBusy(true);setError('');
    try{
      requestId.current ||= crypto.randomUUID();
      await api.submitSpeakerQuestion(event.id,{token,request_id:requestId.current,speaker_id:speaker||null,anonymous:anonymousOnly||anonymous,body:body.trim()});
      setSent(true);setBody('');requestId.current=null;
    }catch(e){setError(e.message||'Your question could not be sent. Please retry.')}finally{sending.current=false;setBusy(false)}
  }
  function edit(fn){fn();requestId.current=null}
  return <section className="card speaker-question-card" aria-label="Ask the speakers">
    <span className="eyebrow">YOUR QUESTIONS MATTER</span><h2>Ask the speakers</h2>
    <p>Send a private question for the organising team to collect for the speakers.</p>
    {!open?<button type="button" className="primary" onClick={()=>setOpen(true)}>Ask the speakers</button>:sent?<div role="status"><h3>Question received</h3><p>The organising team can now see your question. It may be covered during the seminar.</p><button type="button" className="text-button" onClick={()=>setSent(false)}>Ask another question →</button></div>:<form onSubmit={submit} className="speaker-question-form">
      <label>Who is your question for?<select value={speaker} disabled={busy} onChange={e=>edit(()=>setSpeaker(e.target.value))}><option value="">Any speaker</option>{speakers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      {loadError&&<p role="status">{loadError}</p>}
      <label>Your question<textarea required maxLength={3000} rows={5} value={body} disabled={busy} onChange={e=>edit(()=>setBody(e.target.value))} placeholder="What would you like to ask?"/></label>
      <span className="small">{body.length}/3000 characters</span>
      {!anonymousOnly&&<fieldset><legend>How should we identify you?</legend><label><input type="radio" name="speaker-question-identity" checked={anonymous} disabled={busy} onChange={()=>edit(()=>setAnonymous(true))}/> Send anonymously</label><label><input type="radio" name="speaker-question-identity" checked={!anonymous} disabled={busy} onChange={()=>edit(()=>setAnonymous(false))}/> Include my name{guestName?`: ${guestName}`:''}</label></fieldset>}
      <p className="small">{(anonymousOnly||anonymous)?'Your name and guest ID are not stored with this question. Avoid identifying details in your text.':'Your registration name will be shown to the organising team with this question.'} Questions are not published to other guests.</p>
      {previewMock&&<p role="status">Preview only. No question will be sent.</p>}
      {offline&&<p role="status">Connect to the internet before sending your question.</p>}
      {error&&<p role="alert">{error}</p>}
      <div className="speaker-question-actions"><button className="primary" type="submit" disabled={busy||previewMock||offline||!token||!body.trim()}>{busy?'Sending…':'Send question'}</button><button className="text-button" type="button" disabled={busy} onClick={()=>setOpen(false)}>Close</button></div>
    </form>}
  </section>;
}
