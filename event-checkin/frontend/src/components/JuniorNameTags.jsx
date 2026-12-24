import {useEffect,useRef,useState} from 'react'
import {makeNameTagPdf,renderNameTag,NAME_TAG_LAYOUTS,nameTagGeometry} from '../utils/juniorNameTags.mjs'
import sampleQr from '../assets/junior-name-tag-preview-qr.png'
import './JuniorNameTags.css'

const roomOf=person=>String(person.classroom||'').trim()
const inRoom=(person,room)=>room==='all'||(room==='__unassigned__'?!roomOf(person):roomOf(person)===room)

export default function JuniorNameTags({children:people=[],call,eventName,disabled=false,initialClassroom='all'}) {
 const [open,setOpen]=useState(false),[selected,setSelected]=useState([])
 const [classroom,setClassroom]=useState('all'),[room,setRoom]=useState(true),[qr,setQr]=useState(true)
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 const [layout,setLayout]=useState('A'),[colours,setColours]=useState('red-black'),[output,setOutput]=useState('brother'),[preview,setPreview]=useState(''),[previewError,setPreviewError]=useState('')
 const dialog=useRef(null)
 const rooms=[...new Set(people.map(roomOf).filter(Boolean))].sort((a,b)=>a.localeCompare(b))
 const shown=people.filter(person=>inRoom(person,classroom))
 const chosen=shown.filter(person=>selected.includes(person.id))
 const geometry=nameTagGeometry(layout,output)
 useEffect(()=>{
  if(!open)return
  let current=true;setPreviewError('')
  renderNameTag({name:'Aminah Example',reference:'DEMO-001',classroom:'Group D - Class 1, Ages 7–8 (Chamber)',age_group:'Group D',badge_data_url:sampleQr},{layout,colours,eventName,room,qr,sample:true})
   .then(canvas=>{if(current)setPreview(canvas.toDataURL('image/png'))}).catch(error=>{if(current){setPreview('');setPreviewError(error.message)}})
  return()=>{current=false}
 },[open,layout,colours,eventName,room,qr])
 useEffect(()=>{
  if(!open)return
  const previous=document.activeElement,element=dialog.current
  element?.showModal()
  return()=>{element?.close();previous?.focus()}
 },[open])
 function start(){
  const scope=initialClassroom==='__unassigned__'||rooms.includes(initialClassroom)?initialClassroom:'all'
  setClassroom(scope);setSelected(people.length===1?[people[0].id]:[]);setError('');setOpen(true)
 }
 async function generate(print){
  if(busy||!chosen.length)return
  const tab=print?window.open('about:blank','_blank'):null
  if(tab){tab.opener=null;tab.document.title='Preparing name tags';tab.document.body.textContent='Preparing name tags…'}
  setBusy(true);setError('')
  try{
   const records=[]
   for(const person of chosen){
    const current=await call('/children/'+encodeURIComponent(person.id))
    if(!inRoom(current,classroom))throw new Error('A selected child’s classroom changed. Choose the classroom again before printing.')
    records.push(current)
   }
   const pdf=await makeNameTagPdf(records,{eventName,room,qr,layout,colours,output})
   if(print&&tab){pdf.autoPrint();const url=pdf.output('bloburl');tab.location.href=url;setTimeout(()=>URL.revokeObjectURL(url),300000)}
   else {
    const suffix=classroom==='all'?'':classroom==='__unassigned__'?'-Unassigned':'-'+classroom.replace(/[^\p{L}\p{N}]+/gu,'-').replace(/^-|-$/g,'').slice(0,80)
    pdf.save('JP-name-tags-'+layout+suffix+'.pdf')
    if(print)setError('The print window was blocked. Open the downloaded PDF to print.')
   }
  }catch(e){tab?.close();setError(e.message||'Unable to prepare name tags. Please try again.')}finally{setBusy(false)}
 }
 function keydown(e){
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();if(!busy)setOpen(false)}
  if(e.key==='Tab'){
   const controls=[...e.currentTarget.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled)')]
   const first=controls[0],last=controls.at(-1)
   if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}
   else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
  }
 }
 return <>
  <button className="jp-primary jp-name-tags-trigger" type="button" disabled={disabled||!people.length} onClick={start}>{people.length===1?'Print name tag':'Print name tags'}</button>
  {open&&<dialog onCancel={e=>{e.preventDefault();e.stopPropagation();if(!busy)setOpen(false)}} aria-labelledby="jnt-title" className="jnt-dialog" ref={dialog} onKeyDown={keydown}>
   <header><h2 id="jnt-title">JP name tags</h2><button type="button" disabled={busy} onClick={()=>setOpen(false)} aria-label="Close name tags">×</button></header>
   <p>Name and participant ID are included. Choose a classroom, select its children, then print or download.</p>
   <fieldset className="jnt-layouts"><legend>Choose a layout</legend><div role="radiogroup" aria-label="Name tag layout">{NAME_TAG_LAYOUTS.map(item=><label key={item.id} className={layout===item.id?'jnt-layout-selected':''}><input type="radio" name="name-tag-layout" value={item.id} checked={layout===item.id} disabled={busy} onChange={()=>setLayout(item.id)}/><span><strong>{item.id} · {item.name}</strong><small>{item.description}</small></span></label>)}</div></fieldset>
   <figure className="jnt-preview" aria-label="Name tag preview">{preview?<img src={preview} alt={`Layout ${layout} preview with sample details`}/>:<p role="status">{previewError||'Preparing preview…'}</p>}<figcaption>Sample preview · {geometry.width.toFixed(2)} × {geometry.height.toFixed(2)} mm finished card</figcaption></figure>
   <div className="jnt-print-options"><label>Print colours<select aria-label="Name tag colours" value={colours} disabled={busy} onChange={e=>setColours(e.target.value)}><option value="red-black">Red and black</option><option value="black">Black only</option></select></label><label>Paper / PDF size<select aria-label="Name tag paper" value={output} disabled={busy} onChange={e=>setOutput(e.target.value)}><option value="brother">Brother 62 mm roll · with trim guides</option><option value="card">Exact ID card · 85.6 × 54 mm</option></select></label></div>
   {people.length>1&&<label className="jnt-classroom">Classroom<select aria-label="Name tag classroom" value={classroom} disabled={busy} onChange={e=>{setClassroom(e.target.value);setSelected([]);setError('')}}>
    <option value="all">All classrooms ({people.length})</option>
    {rooms.map(value=><option key={value} value={value}>{value} ({people.filter(person=>roomOf(person)===value).length})</option>)}
    {(classroom==='__unassigned__'||people.some(person=>!roomOf(person)))&&<option value="__unassigned__">Not assigned ({people.filter(person=>!roomOf(person)).length})</option>}
   </select></label>}
   <div className="jnt-options"><label><input type="checkbox" checked={room} disabled={busy} onChange={e=>setRoom(e.target.checked)}/>Classroom / group</label><label><input type="checkbox" checked={qr} disabled={busy} onChange={e=>setQr(e.target.checked)}/>Existing badge QR</label></div>
   <p className="jnt-media-note">{output==='brother'?'Brother QL-820NWB · 62 mm roll · 85.6 mm cut length. Trim the dotted guides for the standard ID-card size.':'Exact ID-card PDF · 85.6 × 54 mm (54 × 85.6 mm for portrait). Use matching paper or a card printer.'} Print at actual size (100%).{colours==='red-black'&&' For Brother colour printing, load DK-2251 black/red stock and choose Black/Red in the printer settings.'}</p>
   <div className="jnt-select"><strong>{chosen.length} selected · {shown.length} shown</strong><button type="button" disabled={busy||!shown.length} onClick={()=>setSelected(shown.map(person=>person.id))}>Select all shown</button><button type="button" disabled={busy} onClick={()=>setSelected([])}>Clear</button></div>
   <div className="jnt-people">{shown.map(person=><label key={person.id}><input type="checkbox" disabled={busy} checked={selected.includes(person.id)} onChange={e=>setSelected(ids=>e.target.checked?[...ids,person.id]:ids.filter(id=>id!==person.id))}/><span><strong>{person.name}</strong><small>{person.reference||'No participant ID'}{person.classroom?' · '+person.classroom:''}</small></span></label>)}</div>
   <p>Print from a device connected to the printer, or download the PDF to print elsewhere. Printing does not check anyone in.</p>
   {error&&<p role="alert">{error}</p>}
   <footer><button type="button" disabled={busy} onClick={()=>setOpen(false)}>Close</button><button type="button" disabled={busy||!chosen.length} onClick={()=>generate(false)}>Download PDF</button><button type="button" disabled={busy||!chosen.length} onClick={()=>generate(true)}>{busy?'Preparing…':'Print'}</button></footer>
  </dialog>}
 </>
}
