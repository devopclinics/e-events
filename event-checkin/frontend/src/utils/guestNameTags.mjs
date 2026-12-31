import {nameTagGeometry} from './juniorNameTags.mjs'

export const GUEST_TAG_LAYOUTS=[{id:'A',name:'Name first'},{id:'B',name:'Table code first'}]
const MM_PER_PT=25.4/72

export function guestTagBrand(event={}){
 const parts=String(event.name||'Your event').split('·').map(value=>value.trim()).filter(Boolean)
 const heading=parts.length>1?parts.at(-1).replace(/^the\s+/i,''):parts[0]||'Your event'
 let date=''
 try{
  const raw=String(event.event_date||'');const dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(raw)
  const parsed=new Date(raw&&raw.includes('T')&&!/(Z|[+-]\d{2}:\d{2})$/i.test(raw)?raw+'Z':raw)
  if(Number.isFinite(parsed.getTime()))date=new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',year:'numeric',timeZone:dateOnly?'UTC':event.timezone||'UTC'}).format(parsed)
 }catch{/* A missing/invalid event date is not invented. */}
 return {heading,footer:parts.length>1?parts.slice(0,-1).join(' · '):'',date}
}

export function guestTagPeople(data,eventId){
 if(!data?.event||data.event.id!==eventId||!Array.isArray(data.guests)||!Array.isArray(data.tables))throw new Error('The event or guest list could not be verified. Reload and try again.')
 const tables=new Map(data.tables.filter(table=>!table.event_id||table.event_id===eventId).map(table=>[table.id,table]))
 const people=[]
 for(const guest of data.guests){
  const table=tables.get(guest.table_id)
  if(guest.event_id&&guest.event_id!==eventId)continue
  if(guest.rsvp_status!=='confirmed'||guest.is_test||!table?.name?.trim())continue
  const first=String(guest.first_name||'').trim(),last=String(guest.last_name||'').trim(),name=[first,last].filter(Boolean).join(' ')
  if(!name)continue
  people.push({id:guest.id,first_name:first,last_name:last,name,table_id:table.id,table_code:table.name.trim(),table_sort:table.sort_order||0,signature:JSON.stringify([first,last,table.id,table.name.trim()])})
 }
 if(new Set(people.map(person=>person.id)).size!==people.length)throw new Error('The guest list contains duplicate records. Reload before printing.')
 return people.sort((a,b)=>a.table_sort-b.table_sort||a.table_code.localeCompare(b.table_code,undefined,{numeric:true})||a.last_name.localeCompare(b.last_name)||a.first_name.localeCompare(b.first_name))
}

function rectangle(ctx,x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.lineTo(x+w-r,y);ctx.quadraticCurveTo(x+w,y,x+w,y+r);ctx.lineTo(x+w,y+h-r);ctx.quadraticCurveTo(x+w,y+h,x+w-r,y+h);ctx.lineTo(x+r,y+h);ctx.quadraticCurveTo(x,y+h,x,y+h-r);ctx.lineTo(x,y+r);ctx.quadraticCurveTo(x,y,x+r,y);ctx.closePath()}

export async function renderGuestNameTag(person,{layout='A',event={},sample=false}={}){
 if(!GUEST_TAG_LAYOUTS.some(item=>item.id===layout))throw new Error('Choose a valid name-tag layout.')
 if(!person?.name?.trim()||!person?.table_code?.trim())throw new Error('A guest name and assigned table code are required.')
 await document.fonts?.ready
 const {width,height}=nameTagGeometry(layout,'card'),scale=12
 const canvas=document.createElement('canvas');canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale)
 const ctx=canvas.getContext('2d',{alpha:false});if(!ctx)throw new Error('Name-tag rendering is unavailable on this device.')
 ctx.scale(canvas.width/width,canvas.height/height);ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);ctx.textBaseline='top'
 ctx.strokeStyle='#000';ctx.lineWidth=.25;rectangle(ctx,.25,.25,width-.5,height-.5,2.6);ctx.stroke()
 function text(value,{x,y,w,h,pt=8,minPt=5,weight=700,color='#000',align='left',center=false}={}){
  const lines=(Array.isArray(value)?value:[value]).map(line=>String(line||'').trim()).filter(Boolean);if(!lines.length)return
  let size=pt
  for(;size>=minPt;size-=.25){ctx.font=`${weight} ${size*MM_PER_PT}px Arial, sans-serif`;if(lines.every(line=>ctx.measureText(line).width<=w)&&lines.length*size*MM_PER_PT*1.04<=h)break}
  if(size<minPt)throw new Error('A name-tag field is too long for '+person.name+'. Review the name or table code before printing.')
  const lineHeight=size*MM_PER_PT*1.04,top=y+(center?(h-lines.length*lineHeight)/2:0);ctx.fillStyle=color
  lines.forEach((line,index)=>{const measured=ctx.measureText(line).width;ctx.fillText(line,x+(align==='center'?(w-measured)/2:align==='right'?w-measured:0),top+index*lineHeight)})
 }
 const brand=guestTagBrand(event)
 text(brand.heading.toUpperCase(),{x:3.5,y:3.6,w:57,h:4,pt:7.8,minPt:4.5,weight:800})
 text(brand.date.toUpperCase(),{x:62,y:3.8,w:20,h:3,pt:6.4,minPt:4.5,weight:400,align:'right'})
 let lines=[person.first_name,person.last_name].filter(Boolean)
 if(!lines.length){const words=person.name.trim().split(/\s+/),split=Math.ceil(words.length/2);lines=[words.slice(0,split).join(' '),words.slice(split).join(' ')].filter(Boolean)}
 text(lines,{x:3.5,y:layout==='A'?11:32,w:78.6,h:layout==='A'?20:14,pt:layout==='A'?24:18,minPt:7,weight:800})
 ctx.fillStyle='#000';rectangle(ctx,3.5,layout==='A'?34:11,78.6,layout==='A'?12:18,1);ctx.fill()
 text(person.table_code,{x:5.5,y:layout==='A'?34:11,w:74.6,h:layout==='A'?12:18,pt:layout==='A'?28:36,minPt:8,weight:800,color:'#fff',align:'center',center:true})
 text(brand.footer.toUpperCase(),{x:3.5,y:48,w:78.6,h:2.5,pt:5.8,minPt:4.3,weight:400})
 if(sample)text('DESIGN SAMPLE · FICTIONAL GUEST · NOT ASSIGNED',{x:3.5,y:51,w:78.6,h:2,pt:4.5,minPt:3.8,weight:400,color:'#555'})
 return canvas
}

export async function makeGuestNameTagPdf(people,{layout='A',output='brother',event={},onProgress}={}){
 if(!people.length)throw new Error('Select at least one guest.')
 if(!GUEST_TAG_LAYOUTS.some(item=>item.id===layout))throw new Error('Choose a valid name-tag layout.')
 const {pageWidth,pageHeight,width,height,x,y,trim}=nameTagGeometry(layout,output)
 const {jsPDF}=await import('jspdf');const pdf=new jsPDF({orientation:'landscape',unit:'mm',format:[pageWidth,pageHeight],compress:true})
 for(let index=0;index<people.length;index++){
  const canvas=await renderGuestNameTag(people[index],{layout,event})
  if(index)pdf.addPage([pageWidth,pageHeight],'landscape')
  pdf.addImage(canvas.toDataURL('image/png'),'PNG',x,y,width,height,undefined,'FAST');canvas.width=1;canvas.height=1
  if(trim){pdf.setDrawColor(0);pdf.setLineWidth(.1);pdf.setLineDashPattern([1,1],0);pdf.line(1.5,y,pageWidth-1.5,y);pdf.line(1.5,y+height,pageWidth-1.5,y+height);pdf.setLineDashPattern([],0)}
  onProgress?.(index+1,people.length)
  if(index%5===4)await new Promise(resolve=>setTimeout(resolve,0))
 }
 return pdf
}
