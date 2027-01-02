import {useEffect,useId,useRef,useState} from 'react'
import {GUEST_TAG_LAYOUTS,guestTagBrand,guestTagPeople,makeGuestNameTagPdf,renderGuestNameTag} from '../utils/guestNameTags.mjs'
import './GuestNameTags.css'

export default function GuestNameTags({eventId,event,loadRoster,guestIds,autoOpen=false,disabled=false}){
 const [open,setOpen]=useState(false),[data,setData]=useState(null),[people,setPeople]=useState([]),[selected,setSelected]=useState([])
 const [table,setTable]=useState('all'),[query,setQuery]=useState(''),[layout,setLayout]=useState('C'),[output,setOutput]=useState('brother')
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[preview,setPreview]=useState(''),[progress,setProgress]=useState('')
 const dialog=useRef(null),alive=useRef(true),operation=useRef(false),autoOpened=useRef(false),titleId=useId()
 const restrict=guestIds?new Set(guestIds):null
 const allowed=people.filter(person=>!restrict||restrict.has(person.id))
 const shown=allowed.filter(person=>(table==='all'||person.table_id===table)&&person.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
 const selectedPeople=allowed.filter(person=>selected.includes(person.id))
 const tableOptions=[...new Map(allowed.map(person=>[person.table_id,{id:person.table_id,name:person.table_code}])).values()]
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[])
 useEffect(()=>{
  if(!open)return
  const previous=document.activeElement,element=dialog.current;element?.showModal()
  return()=>{element?.close();previous?.focus()}
 },[open])
 useEffect(()=>{
  if(!autoOpen||autoOpened.current||disabled||!eventId||!event)return
  autoOpened.current=true;start()
 },[autoOpen,disabled,eventId,event]) // Auto-open only once for this event instance.
 useEffect(()=>{
  if(!open)return
  let current=true
  renderGuestNameTag({name:'Amina Yusuf',first_name:'Amina',last_name:'Yusuf',table_code:'PURPOSE',seat_number:'5'},{layout,event:data?.event||event,sample:true})
   .then(canvas=>{if(current)setPreview(canvas.toDataURL('image/png'))}).catch(e=>{if(current){setPreview('');setError(e.message)}})
  return()=>{current=false}
 },[open,layout,data?.event,event])
 async function refresh(){
  if(operation.current)return
  operation.current=true;setBusy(true);setError('');setProgress('Loading current guests and tables…')
  try{
   const fresh=await loadRoster(eventId),next=guestTagPeople(fresh,eventId)
   if(!alive.current)return
   setData(fresh);setPeople(next);setTable('all');setQuery('');setSelected(guestIds?next.filter(person=>guestIds.includes(person.id)).map(person=>person.id):[])
  }catch(e){if(alive.current){setData(null);setPeople([]);setSelected([]);setError(e.message||'Guests could not be loaded.')}}
  finally{operation.current=false;if(alive.current){setBusy(false);setProgress('')}}
 }
 function start(){if(disabled||operation.current)return;setOpen(true);setError('');setSelected([]);refresh()}
 function close(){if(!operation.current)setOpen(false)}
 async function generate(print){
  if(operation.current||!selectedPeople.length)return
  operation.current=true
  const tab=print?window.open('about:blank','_blank'):null
  if(tab){tab.opener=null;tab.document.title='Preparing name tags';tab.document.body.textContent='Preparing name tags…'}
  setBusy(true);setError('');setProgress('Checking current assignments…')
  try{
   async function currentRecords(){
    const fresh=await loadRoster(eventId),freshPeople=guestTagPeople(fresh,eventId),byId=new Map(freshPeople.map(person=>[person.id,person]))
    if(!alive.current)throw new Error('Printing cancelled because the event changed.')
    const changed=selectedPeople.some(person=>byId.get(person.id)?.signature!==person.signature)||JSON.stringify(guestTagBrand(fresh.event))!==JSON.stringify(guestTagBrand(data.event))
    if(changed){setData(fresh);setPeople(freshPeople);setSelected([]);setTable('all');throw new Error('A selected guest’s name, confirmation or table changed. Review the updated list and select again.')}
    return {fresh,current:selectedPeople.map(person=>byId.get(person.id))}
   }
   const {fresh,current}=await currentRecords()
   const pdf=await makeGuestNameTagPdf(current,{layout,output,event:fresh.event,onProgress:(n,total)=>{if(alive.current)setProgress(`Preparing ${n} of ${total} tags…`)}})
   setProgress('Checking assignments before opening the PDF…')
   await currentRecords()
   if(!alive.current)throw new Error('Printing cancelled because the event changed.')
   const suffix=table==='all'?'': '-'+String(tableOptions.find(item=>item.id===table)?.name||'selected').replace(/[^\p{L}\p{N}]+/gu,'-')
   if(print&&tab){pdf.autoPrint();const url=pdf.output('bloburl');tab.location.href=url;setTimeout(()=>URL.revokeObjectURL(url),300000)}
   else{pdf.save(`Guest-name-tags-${layout}${suffix}.pdf`);if(print)setError('The print window was blocked. Open the downloaded PDF to print.')}
  }catch(e){tab?.close();if(alive.current)setError(e.message||'Name tags could not be prepared. Please try again.')}
  finally{operation.current=false;if(alive.current){setBusy(false);setProgress('')}}
 }
 function keydown(e){
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}
  if(e.key==='Tab'){
   const controls=[...e.currentTarget.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled)')],first=controls[0],last=controls.at(-1)
   if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}
   else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
  }
 }
 const unassigned=data?.guests.filter(guest=>guest.rsvp_status==='confirmed'&&!guest.is_test&&!people.some(person=>person.id===guest.id)).length||0
 return <>
  <button type="button" className="rr-btn secondary gnt-trigger" disabled={disabled||!eventId} onClick={start}>{guestIds?.length===1?'Print name tag':'Print name tags'}</button>
  {open&&<dialog className="gnt-dialog" aria-labelledby={titleId} ref={dialog} onKeyDown={keydown} onCancel={e=>{e.preventDefault();e.stopPropagation();close()}}>
   <header><div><h2 id={titleId}>Guest name tags</h2><p>{data?.event.name||event?.name||'Your event'}</p></div><button type="button" aria-label="Close name tags" disabled={busy} onClick={close}>×</button></header>
   <p>Print confirmed guests with assigned tables. Tags show the guest name, saved table assignment and seat when available.</p>
   <fieldset className="gnt-layouts" disabled={busy}><legend>Layout</legend>{GUEST_TAG_LAYOUTS.map(item=><label key={item.id}><input type="radio" name={'guest-layout-'+titleId} checked={layout===item.id} onChange={()=>setLayout(item.id)}/><span>{item.id} · {item.name}</span></label>)}</fieldset>
   <figure className="gnt-preview">{preview?<img src={preview} alt={`Layout ${layout} name-tag preview with fictional details`}/>:<p>Preparing preview…</p>}<figcaption>Fictional preview · 85.6 × 53.98 mm finished card</figcaption></figure>
   <div className="gnt-fields"><label>Table<select aria-label="Name tag table" disabled={busy||!data} value={table} onChange={e=>{setTable(e.target.value);setSelected([]);setError('')}}><option value="all">All tables ({allowed.length} guests)</option>{tableOptions.map(item=><option key={item.id} value={item.id}>{item.name} ({allowed.filter(person=>person.table_id===item.id).length})</option>)}</select></label><label>Paper / PDF size<select aria-label="Name tag paper" disabled={busy} value={output} onChange={e=>setOutput(e.target.value)}><option value="brother">Brother 62 mm roll · trim guides</option><option value="card">Exact ID card · 85.6 × 53.98 mm</option></select></label></div>
   <label className="gnt-search">Find a guest<input type="search" value={query} disabled={busy} onChange={e=>setQuery(e.target.value)} placeholder="Search by name"/></label>
   <div className="gnt-selection"><strong>{selectedPeople.length} selected · {shown.length} shown</strong><button type="button" disabled={busy||!shown.length} onClick={()=>setSelected(shown.map(person=>person.id))}>Select all shown</button><button type="button" disabled={busy} onClick={()=>setSelected([])}>Clear</button></div>
   <div className="gnt-people">{shown.map(person=><label key={person.id}><input type="checkbox" disabled={busy} checked={selected.includes(person.id)} onChange={e=>setSelected(ids=>e.target.checked?[...ids,person.id]:ids.filter(id=>id!==person.id))}/><span><strong>{person.name}</strong><small>{person.table_code}</small></span></label>)}{data&&!shown.length&&<p>No eligible guests match this selection.</p>}</div>
   {!!unassigned&&<p className="gnt-note">{unassigned} confirmed guest{unassigned===1?' needs':'s need'} a table or complete name before printing.</p>}
   <p className="gnt-note">{layout==='C'?'Black and red print; use compatible two-colour label stock.':'Black-only print.'} {output==='brother'?'Use a 62 mm roll with 85.6 mm cut length; trim to the dotted guides.':'Use matching card media.'} Print at actual size / 100%. Use a device connected to the printer, or download the PDF to print elsewhere. Printing does not check anyone in or send messages.</p>
   {progress&&<p role="status">{progress}</p>}{error&&<p className="gnt-error" role="alert">{error}</p>}
   <footer><button type="button" disabled={busy} onClick={refresh}>Reload list</button><button type="button" disabled={busy||!selectedPeople.length} onClick={()=>generate(false)}>Download PDF</button><button type="button" disabled={busy||!selectedPeople.length} onClick={()=>generate(true)}>Print</button></footer>
  </dialog>}
 </>
}
