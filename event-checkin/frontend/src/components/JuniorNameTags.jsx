import {useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {makeNameTagPdf} from '../utils/juniorNameTags.mjs'
import './JuniorNameTags.css'

export default function JuniorNameTags({children:people=[],call,eventName,disabled=false}) {
 const [open,setOpen]=useState(false),[selected,setSelected]=useState([]),[room,setRoom]=useState(true),[qr,setQr]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const dialog=useRef(null)
 useEffect(()=>{if(!open)return;const previous=document.activeElement;const element=dialog.current;element?.showModal();return()=>{element?.close();previous?.focus()}},[open])
 function start(){setSelected(people.length===1?[people[0].id]:[]);setError('');setOpen(true)}
 async function generate(print){
  if(busy||!selected.length)return
  const tab=print?window.open('about:blank','_blank'):null
  if(tab){tab.opener=null;tab.document.title='Preparing name tags';tab.document.body.textContent='Preparing name tags…'}
  setBusy(true);setError('')
  try{
   const records=[]
   for(const id of selected)records.push(await call('/children/'+encodeURIComponent(id)))
   const pdf=await makeNameTagPdf(records,{eventName,room,qr})
   if(print&&tab){pdf.autoPrint();const url=pdf.output('bloburl');tab.location.href=url;setTimeout(()=>URL.revokeObjectURL(url),300000)}
   else {pdf.save('JP-name-tags.pdf');if(print)setError('The print window was blocked. Open the downloaded PDF to print.')}
  }catch(e){tab?.close();setError(e.message||'Unable to prepare name tags. Please try again.')}finally{setBusy(false)}
 }
 return <><button type="button" disabled={disabled||!people.length} onClick={start}>{people.length===1?'Print name tag':'Print name tags'}</button>{open&&createPortal(<dialog onCancel={e=>{e.preventDefault();e.stopPropagation();if(!busy)setOpen(false)}} aria-labelledby="jnt-title" className="jnt-dialog" ref={dialog} onKeyDown={e=>{if(e.key==='Escape'){e.stopPropagation();if(!busy)setOpen(false)};if(e.key==='Tab'){const controls=[...e.currentTarget.querySelectorAll('button:not(:disabled),input:not(:disabled)')];const first=controls[0],last=controls.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}}}}><header><h2 id="jnt-title">JP name tags</h2><button type="button" disabled={busy} onClick={()=>setOpen(false)} aria-label="Close name tags">×</button></header><p>Name and participant ID are included. Choose any extra details.</p><div className="jnt-options"><label><input type="checkbox" checked={room} disabled={busy} onChange={e=>setRoom(e.target.checked)}/>Classroom / group</label><label><input type="checkbox" checked={qr} disabled={busy} onChange={e=>setQr(e.target.checked)}/>Existing badge QR</label></div><p>Brother QL-820NWB · 62 mm continuous roll · 100 mm cut length. Print at actual size (100%).</p><div className="jnt-select"><strong>{selected.length} selected</strong><button type="button" disabled={busy} onClick={()=>setSelected(people.map(p=>p.id))}>Select all shown</button><button type="button" disabled={busy} onClick={()=>setSelected([])}>Clear</button></div><div className="jnt-people">{people.map(p=><label key={p.id}><input type="checkbox" disabled={busy} checked={selected.includes(p.id)} onChange={e=>setSelected(ids=>e.target.checked?[...ids,p.id]:ids.filter(id=>id!==p.id))}/><span><strong>{p.name}</strong><small>{p.reference||'No participant ID'}{p.classroom?' · '+p.classroom:''}</small></span></label>)}</div><p>Print from a device connected to the printer, or download the PDF to print elsewhere. Printing does not check anyone in.</p>{error&&<p role="alert">{error}</p>}<footer><button type="button" disabled={busy} onClick={()=>setOpen(false)}>Close</button><button type="button" disabled={busy||!selected.length} onClick={()=>generate(false)}>Download PDF</button><button type="button" disabled={busy||!selected.length} onClick={()=>generate(true)}>{busy?'Preparing…':'Print'}</button></footer></dialog>,document.body)}</>
}
