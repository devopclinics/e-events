import {nameTagGeometry} from './juniorNameTags.mjs'

export const GUEST_TAG_LAYOUTS=[{id:'A',name:'Name first'},{id:'B',name:'Table code first'},{id:'C',name:'Red & black · vertical branding'}]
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
  people.push({id:guest.id,first_name:first,last_name:last,name,table_id:table.id,table_code:table.name.trim(),seat_number:String(guest.seat_number||'').trim(),qr_image_url:'/api/events/'+encodeURIComponent(eventId)+'/guests/'+encodeURIComponent(guest.id)+'/qr.png',table_sort:table.sort_order||0,signature:JSON.stringify([first,last,table.id,table.name.trim(),guest.seat_number||''])})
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
 if(layout==='C'){
  ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height)
  ctx.strokeStyle='#ff0000';ctx.lineWidth=.35
  for(const x of [6.5,width-6.5]){ctx.beginPath();ctx.moveTo(x,2);ctx.lineTo(x,height-2);ctx.stroke()}
  for(const [x,angle] of [[3.5,-Math.PI/2],[width-3.5,Math.PI/2]]){
   ctx.save();ctx.translate(x,height/2);ctx.rotate(angle);ctx.fillStyle='#ff0000';ctx.font='700 1.8px Arial, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('festio.events',0,0);ctx.restore()
  }
  const brand=guestTagBrand(event)
  text(/readiness lab/i.test(brand.heading)?'THE READINESS LAB':brand.heading.toUpperCase(),{x:8,y:3,w:width-16,h:5,pt:11,minPt:5,color:'#ff0000',align:'center'})
  const lines=[person.first_name?.toLocaleUpperCase(),person.last_name].filter(Boolean)
  text(lines.length?lines:[person.name.toLocaleUpperCase()],{x:8,y:12,w:43,h:25,pt:24,minPt:5,align:'center',center:true})
  const qx=54,qy=13,qs=23
  if(sample){
   ctx.fillStyle='#000'
   for(const [x,y] of [[qx+2,qy+2],[qx+15,qy+2],[qx+2,qy+15]]){ctx.fillRect(x,y,6,6);ctx.fillStyle='#fff';ctx.fillRect(x+1,y+1,4,4);ctx.fillStyle='#000';ctx.fillRect(x+2,y+2,2,2)}
   text('SAMPLE QR',{x:qx,y:qy+qs,w:qs,h:3,pt:4,minPt:3,align:'center'})
  }else{
   if(!person.qr_image_url)throw new Error('Guest QR unavailable. Reload the guest list.')
   const image=new Image();await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(new Error('Unable to load QR for '+person.name+'. Retry before printing.'));image.src=person.qr_image_url})
   ctx.imageSmoothingEnabled=false;ctx.drawImage(image,qx,qy,qs,qs)
  }
  text('TABLE: '+person.table_code+(person.seat_number?'  |  SEAT: '+person.seat_number:''),{x:8,y:41,w:width-16,h:7,pt:12,minPt:5,align:'center',center:true})
  if(sample)text('DESIGN SAMPLE · NOT ASSIGNED',{x:8,y:50,w:width-16,h:2,pt:4,minPt:3,align:'center'})
  return canvas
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
