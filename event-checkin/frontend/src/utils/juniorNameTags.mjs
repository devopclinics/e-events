// Render text through the browser so names retain Unicode glyphs in the PDF.
export async function makeNameTagPdf(people,{eventName='',room=true,qr=true}={}) {
 if(!people.length)throw new Error('Select at least one junior.')
 const {jsPDF}=await import('jspdf')
 const pdf=new jsPDF({orientation:'landscape',unit:'mm',format:[100,62],compress:true})
 const scale=12
 for(let index=0;index<people.length;index++){
  const person=people[index]
  const canvas=document.createElement('canvas');canvas.width=100*scale;canvas.height=62*scale
  const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#000';ctx.textBaseline='top'
  const left=4*scale,width=(qr?62:92)*scale
  function text(value,y,size,maxLines=1){
   const content=String(value||'').trim();if(!content)return
   let font=size,lines=[]
   for(;font>=10;font--){
    ctx.font=`700 ${font}px Arial, sans-serif`;lines=['']
    for(const word of content.split(/\s+/)){
     const last=lines.length-1,candidate=lines[last]?lines[last]+' '+word:word
     if(ctx.measureText(candidate).width>width&&lines[last])lines.push(word);else lines[last]=candidate
    }
    if(lines.length<=maxLines&&lines.every(line=>ctx.measureText(line).width<=width))break
   }
   if(lines.length>maxLines||lines.some(line=>ctx.measureText(line).width>width))throw new Error('A name-tag field is too long for '+person.name+'. Please review the record.')
   lines.forEach((line,i)=>ctx.fillText(line,left,y*scale+i*font*1.15))
  }
  text(eventName||'Junior Platform',4,28)
  text(person.name,12,64,2)
  text(person.reference?'ID: '+person.reference:'ID not assigned',33,38)
  if(room)text([person.classroom,person.age_group].filter(Boolean).join(' · '),42,30,2)
  if(qr){
   if(!person.badge_data_url?.startsWith('data:image/png;base64,'))throw new Error('Badge QR unavailable for '+person.name+'. Retry or turn off the QR option.')
   const image=new Image();await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(new Error('Unable to load badge QR for '+person.name));image.src=person.badge_data_url})
   ctx.imageSmoothingEnabled=false;ctx.drawImage(image,69*scale,15*scale,27*scale,27*scale)
  }
  ctx.font='18px Arial, sans-serif';ctx.fillText('Identification only · Pickup checks required',left,56*scale)
  if(index)pdf.addPage([100,62],'landscape')
  pdf.addImage(canvas.toDataURL('image/png'),'PNG',0,0,100,62,undefined,'FAST')
 }
 return pdf
}
