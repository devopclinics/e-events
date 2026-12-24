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
  function text(value,y,size,maxLines=1,{x=left,maxWidth=width,weight=700,color='#000',boxHeight=0}={}){
   const content=String(value||'').trim();if(!content)return
   let font=size,lines=[];ctx.fillStyle=color
   for(;font>=10;font--){
    ctx.font=`${weight} ${font}px Arial, sans-serif`;lines=['']
    for(const word of content.split(/\s+/)){
     const last=lines.length-1,candidate=lines[last]?lines[last]+' '+word:word
     if(ctx.measureText(candidate).width>maxWidth&&lines[last])lines.push(word);else lines[last]=candidate
    }
    if(lines.length<=maxLines&&lines.every(line=>ctx.measureText(line).width<=maxWidth))break
   }
   if(lines.length>maxLines||lines.some(line=>ctx.measureText(line).width>maxWidth))throw new Error('A name-tag field is too long for '+person.name+'. Please review the record.')
   const top=y*scale+(boxHeight?Math.max(0,(boxHeight*scale-lines.length*font*1.15)/2):0)
   lines.forEach((line,i)=>ctx.fillText(line,x,top+i*font*1.15))
  }
  text(eventName||'Junior Platform',4,28)
  text(person.name,12,64,2)
  text(person.reference?'ID: '+person.reference:'ID not assigned',33,38)
  if(room){
   ctx.fillStyle='#000';ctx.fillRect(left,43*scale,92*scale,10.2*scale)
   text(person.classroom||'Classroom not assigned',43,42,2,{x:6*scale,maxWidth:88*scale,weight:900,color:'#fff',boxHeight:10.2})
   if(person.age_group&&person.age_group!==person.classroom)text(person.age_group,54.2,20,1,{maxWidth:92*scale,weight:400})
  }
  if(qr){
   if(!person.badge_data_url?.startsWith('data:image/png;base64,'))throw new Error('Badge QR unavailable for '+person.name+'. Retry or turn off the QR option.')
   const image=new Image();await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(new Error('Unable to load badge QR for '+person.name));image.src=person.badge_data_url})
   ctx.imageSmoothingEnabled=false;ctx.drawImage(image,69*scale,15*scale,27*scale,27*scale)
  }
  ctx.fillStyle='#000';ctx.font='16px Arial, sans-serif';ctx.fillText('Identification only · Pickup checks required',left,57*scale)
  if(index)pdf.addPage([100,62],'landscape')
  pdf.addImage(canvas.toDataURL('image/png'),'PNG',0,0,100,62,undefined,'FAST')
 }
 return pdf
}
