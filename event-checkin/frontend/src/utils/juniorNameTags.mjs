export const NAME_TAG_LAYOUTS = [
 {id:'A',name:'Name first',description:'Large name · bold classroom band'},
 {id:'B',name:'Classroom first',description:'Classroom header · prominent ID'},
 {id:'C',name:'Clean outline',description:'Outlined border · lighter coverage'},
 {id:'D',name:'Portrait badge',description:'Vertical card · centred QR'},
]
export const NAME_TAG_RED = '#cf0024'
const MM_PER_PT=25.4/72

export function nameTagGeometry(layout='A',output='brother') {
 if(!NAME_TAG_LAYOUTS.some(item=>item.id===layout))throw new Error('Choose a valid name-tag layout.')
 if(!['brother','card'].includes(output))throw new Error('Choose a valid name-tag paper size.')
 const portrait=layout==='D',width=portrait?53.98:85.6,height=portrait?85.6:53.98
 const pageWidth=output==='brother'&&portrait?62:width
 const pageHeight=output==='brother'&&!portrait?62:height
 return {width,height,pageWidth,pageHeight,x:(pageWidth-width)/2,y:(pageHeight-height)/2,portrait,trim:output==='brother'}
}

// Keep the existing classroom wording; an age suffix can occupy its own line.
export function nameTagClassroom(person) {
 const value=String(person.classroom||'').trim()
 if(!value)return {primary:'CLASSROOM NOT ASSIGNED',secondary:String(person.age_group||'').trim()}
 const split=value.search(/,\s*ages?\b/i)
 return split<0?{primary:value,secondary:person.age_group===value?'':String(person.age_group||'').trim()}:
  {primary:value.slice(0,split).trim(),secondary:value.slice(split+1).trim()}
}

function roundedRect(ctx,x,y,width,height,radius){
 ctx.beginPath();ctx.moveTo(x+radius,y);ctx.lineTo(x+width-radius,y);ctx.quadraticCurveTo(x+width,y,x+width,y+radius)
 ctx.lineTo(x+width,y+height-radius);ctx.quadraticCurveTo(x+width,y+height,x+width-radius,y+height)
 ctx.lineTo(x+radius,y+height);ctx.quadraticCurveTo(x,y+height,x,y+height-radius)
 ctx.lineTo(x,y+radius);ctx.quadraticCurveTo(x,y,x+radius,y);ctx.closePath()
}

// The preview and the PDF use this same renderer. Text goes through browser
// fonts so names retain Unicode glyphs instead of using PDF base-font fallbacks.
export async function renderNameTag(person,{layout='A',colours='red-black',eventName='',room=true,qr=true,sample=false}={}) {
 if(!['red-black','black'].includes(colours))throw new Error('Choose valid name-tag colours.')
 const {width,height,portrait}=nameTagGeometry(layout,'card'),scale=12
 const canvas=document.createElement('canvas');canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale)
 const ctx=canvas.getContext('2d');if(!ctx)throw new Error('Name-tag preview is unavailable on this device.')
 ctx.scale(canvas.width/width,canvas.height/height);ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);ctx.textBaseline='top'
 const accent=colours==='red-black'?NAME_TAG_RED:'#000'
 const border=layout==='C'?accent:'#000'
 ctx.strokeStyle=border;ctx.lineWidth=layout==='C'?.45:.2
 roundedRect(ctx,.5,.5,width-1,height-1,2.5);ctx.stroke()
 function text(value,{x,y,w,h,pt=10,minPt=5,maxLines=1,weight=700,color='#000',align='left',centerY=false}={}){
  const content=String(value||'').trim();if(!content)return
  let lines=[],font=pt
  for(;font>=minPt;font-=.25){
   ctx.font=`${weight} ${font*MM_PER_PT}px Arial, sans-serif`;lines=['']
   for(const [paragraphIndex,paragraph] of content.split(/\n+/).entries()){
    if(paragraphIndex)lines.push('')
    for(const word of paragraph.split(/\s+/)){
     const last=lines.length-1,candidate=lines[last]?lines[last]+' '+word:word
     if(ctx.measureText(candidate).width>w&&lines[last])lines.push(word);else lines[last]=candidate
    }
   }
   if(lines.length<=maxLines&&lines.every(line=>ctx.measureText(line).width<=w)&&lines.length*font*MM_PER_PT*1.06<=h)break
  }
  if(font<minPt)throw new Error('A name-tag field is too long for '+(person.name||'this child')+'. Review the record or choose another layout.')
  const lineHeight=font*MM_PER_PT*1.06,top=y+(centerY?(h-lines.length*lineHeight)/2:0)
  ctx.fillStyle=color
  lines.forEach((line,index)=>{
   const measured=ctx.measureText(line).width
   ctx.fillText(line,x+(align==='center'?(w-measured)/2:0),top+index*lineHeight)
  })
 }
 const classroom=nameTagClassroom(person)
 function classroomBox(x,y,w,h,outline=false,center=false){
  if(!room)return
  if(outline){ctx.strokeStyle=accent;ctx.lineWidth=.45;ctx.strokeRect(x,y,w,h)}
  else{ctx.fillStyle=accent;ctx.fillRect(x,y,w,h)}
  const color=outline?accent:'#fff',align=center?'center':'left',primary=classroom.primary.toUpperCase(),secondary=classroom.secondary.toUpperCase()
  if(secondary){
   text(primary,{x:x+2,y:y+1,w:w-4,h:h*.51,pt:portrait?10.6:11,minPt:6.5,weight:900,color,align,centerY:true})
   text(secondary,{x:x+2,y:y+h*.58,w:w-4,h:h*.31,pt:7,minPt:4.5,color:outline?'#000':'#fff',align,centerY:true})
  }else text(primary,{x:x+2,y:y+1,w:w-4,h:h-2,pt:11,minPt:6.5,maxLines:2,weight:900,color,align,centerY:true})
 }
 const nameWords=String(person.name||'').trim().split(/\s+/)
 const splitName=Math.ceil(nameWords.length/2)
 const displayName=nameWords.length>1?nameWords.slice(0,splitName).join(' ')+'\n'+nameWords.slice(splitName).join(' '):person.name
 const event=eventName||'Junior Platform'
 const id=person.reference||'ID NOT ASSIGNED'
 let qrBox
 if(portrait){
  text(event,{x:3,y:3,w:width-6,h:3,pt:6,minPt:4.5,align:'center'})
  text('JUNIOR PLATFORM',{x:3,y:7,w:width-6,h:3,pt:5.5,color:accent,align:'center'})
  classroomBox(3,12,width-6,12,false,true)
  text(displayName,{x:3,y:29,w:width-6,h:14.5,pt:18,minPt:7,maxLines:2,weight:900,align:'center'})
  text(id,{x:3,y:45,w:width-6,h:4.5,pt:10,minPt:5,weight:900,align:'center'})
  qrBox={x:(width-25)/2,y:52,size:25}
 }else if(layout==='B'){
  classroomBox(3,3,width-6,10)
  text(event,{x:3,y:16,w:width-6,h:3,pt:6.6,minPt:4.5})
  text('JUNIOR PLATFORM',{x:3,y:20,w:width-6,h:3,pt:5})
  text(displayName,{x:3,y:25,w:qr?51:width-6,h:14.5,pt:17.5,minPt:7,maxLines:2,weight:900})
  text(id,{x:3,y:41,w:qr?51:width-6,h:4.5,pt:10,minPt:5,weight:900,color:accent})
  qrBox={x:width-26.7,y:23,size:24}
 }else{
  text(event,{x:3,y:3,w:width-6,h:3,pt:6.6,minPt:4.5,color:layout==='C'?accent:'#000'})
  text('JUNIOR PLATFORM',{x:3,y:7,w:width-6,h:3,pt:5,color:layout==='C'?'#000':accent})
  text(displayName,{x:3,y:12,w:qr?51:width-6,h:16,pt:19,minPt:7,maxLines:2,weight:900})
  text('PARTICIPANT ID',{x:3,y:30,w:qr?51:width-6,h:2.5,pt:5.8})
  text(id,{x:3,y:33,w:qr?51:width-6,h:4.5,pt:10,minPt:5,weight:900})
  classroomBox(3,38,width-6,10,layout==='C')
  qrBox={x:width-26.7,y:10,size:24}
 }
 if(qr){
  if(!person.badge_data_url?.startsWith('data:image/png;base64,'))throw new Error('Badge QR unavailable for '+person.name+'. Retry or turn off the QR option.')
  const image=new Image();await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(new Error('Unable to load badge QR for '+person.name));image.src=person.badge_data_url})
  ctx.imageSmoothingEnabled=false;ctx.drawImage(image,qrBox.x,qrBox.y,qrBox.size,qrBox.size)
 }
 text(sample?'SAMPLE · NOT VALID FOR CHECK-IN OR PICKUP':'Identification only · Pickup checks required',{
  x:3,y:height-(portrait?5.2:4.2),w:width-6,h:2.2,pt:portrait?3.9:4.3,minPt:3.5,align:portrait?'center':'left'
 })
 return canvas
}

export async function makeNameTagPdf(people,options={}) {
 if(!people.length)throw new Error('Select at least one junior.')
 const {layout='A',output='brother'}=options
 const geometry=nameTagGeometry(layout,output),{pageWidth,pageHeight,width,height,x,y}=geometry
 const {jsPDF}=await import('jspdf')
 const orientation=geometry.portrait?'portrait':'landscape'
 const pdf=new jsPDF({orientation,unit:'mm',format:[pageWidth,pageHeight],compress:true})
 for(let index=0;index<people.length;index++){
  const canvas=await renderNameTag(people[index],options)
  if(index)pdf.addPage([pageWidth,pageHeight],orientation)
  pdf.addImage(canvas.toDataURL('image/png'),'PNG',x,y,width,height,undefined,'FAST')
  if(geometry.trim){
   pdf.setDrawColor(0);pdf.setLineWidth(.1);pdf.setLineDashPattern([1,1],0)
   if(geometry.portrait){pdf.line(x,1.5,x,pageHeight-1.5);pdf.line(x+width,1.5,x+width,pageHeight-1.5)}
   else{pdf.line(1.5,y,pageWidth-1.5,y);pdf.line(1.5,y+height,pageWidth-1.5,y+height)}
   pdf.setLineDashPattern([],0)
  }
 }
 return pdf
}
