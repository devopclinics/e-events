import {Fragment,useState} from 'react'
const names={allergy:'Allergy',accommodation:'Accommodation'}
export default function JuniorScreeningFields({profile={},canComplete=false,standardAssigned=false,compact=false}) {
 const [answers,setAnswers]=useState(()=>Object.fromEntries(['allergy','accommodation'].map(k=>[k,typeof profile?.[k]?.value==='boolean'?(profile[k].value?'yes':'no'):''])))
 const [handling,setHandling]=useState({allergy:canComplete&&!compact?'complete_here':'refer',accommodation:canComplete&&!compact?'complete_here':'refer'})
 const [confirmed,setConfirmed]=useState(false)
 const [bands,setBands]=useState({allergy:false,accommodation:false,standard:standardAssigned})
 const required=1+Number(answers.allergy==='yes')+Number(answers.accommodation==='yes')
 const issued=Number(bands.standard)+['allergy','accommodation'].filter(k=>answers[k]==='yes'&&handling[k]==='complete_here'&&bands[k]).length
 const Summary=compact?'details':Fragment
 return <fieldset><legend>Screening &amp; wristbands</legend>
  <p className="jp-muted">Confirm the answers with the adult today. Selections below are saved when you confirm drop-off or screening.</p>
  {['allergy','accommodation'].map(name=><fieldset className="jp-screening-choice" key={name}>
   <legend>{name==='allergy'?'Allergy profile?':'Special accommodation?'}</legend>
   <div>{[['yes','Yes'],['no','No']].map(([value,title])=><label key={value}><input type="radio" name={name} value={value} required checked={answers[name]===value} onChange={()=>{setAnswers({...answers,[name]:value});setBands({...bands,[name]:false});if(compact)setConfirmed(false)}}/>{title}</label>)}</div>
   <small className="jp-screening-source">{profile?.[name]?.source==='registration'?'From registration — confirm today':profile?.[name]?.source==='previous_screening'?'From previous screening — confirm today':'Not recorded — ask the adult'}</small>
   {answers[name]==='yes'&&<>
    {canComplete?<label>{names[name]} handling<select name={name+'_handling'} value={handling[name]} onChange={e=>{setHandling({...handling,[name]:e.target.value});setBands({...bands,[name]:false})}}><option value="complete_here">Complete here</option><option value="refer">Refer to support team</option></select></label>:<><input type="hidden" name={name+'_handling'} value="refer"/><p className="jp-notice">The support team will review the {name} details and issue its additional wristband. Completing this here requires Support desk permission.</p></>}
    {canComplete&&handling[name]==='complete_here'&&<>
     {profile?.[name]?.details&&<details><summary>Saved {name} details</summary><p style={{whiteSpace:'pre-wrap'}}>{profile[name].details}</p></details>}
     <label>{names[name]} details reviewed<textarea name={name+'_notes'} required maxLength={2000} defaultValue={profile?.[name]?.details?.length<=2000?profile[name].details:''} placeholder={'Record the '+name+' details confirmed with the adult.'}/></label>
     <label className="jp-check"><input type="checkbox" name={name+'_wristband_assigned'} required checked={bands[name]} onChange={e=>setBands({...bands,[name]:e.target.checked})}/>{names[name]} wristband physically issued or checked on this child</label>
    </>}
    {canComplete&&handling[name]==='refer'&&<p className="jp-notice">Refer to the support team for {name} review and its additional wristband. Classroom entry waits for this review.</p>}
   </>}
  </fieldset>)}
  <label className="jp-check jp-band-confirm"><input name="screening_wristband_assigned" type="checkbox" required checked={bands.standard} onChange={e=>setBands({...bands,standard:e.target.checked})}/>Standard screening wristband physically issued or checked on this child</label>
  <label className="jp-check"><input name="screening_confirmed" type="checkbox" required checked={compact?confirmed:undefined} onChange={compact?e=>setConfirmed(e.target.checked):undefined}/>I confirmed both screening answers with the adult today</label>
  <Summary>{compact&&<summary>Screening summary · {issued} of {required} bands selected</summary>}<section className="jp-wristband-record" aria-label="Selected screening and wristbands">
   <strong>Selected — not saved yet</strong>
   <p>Allergy: {answers.allergy==='yes'?'Yes':answers.allergy==='no'?'No':'Not answered'} · Accommodation: {answers.accommodation==='yes'?'Yes':answers.accommodation==='no'?'No':'Not answered'}</p>
   <p><strong>{issued} of {required} required bands selected</strong></p>
   <p>Standard screening: {bands.standard?'Issued':'Pending'}</p>
   {['allergy','accommodation'].filter(k=>answers[k]==='yes').map(k=><p key={k}>{names[k]}: {handling[k]==='refer'?'Referred to support team':bands[k]?'Wristband issued':'Wristband pending'}</p>)}
   <p>Every child needs the standard band. Each Yes answer needs an additional band. Confirm below to save these records.</p>
  </section></Summary>
 </fieldset>
}
