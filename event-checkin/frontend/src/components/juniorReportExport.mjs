import {jsPDF} from 'jspdf'
import {juniorEventName} from '../juniorProgramme.mjs'
let fontPromise
const base64=buffer=>{let s='';const bytes=new Uint8Array(buffer);for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(s)}
export function reportFonts(){return fontPromise||(fontPromise=Promise.all(['regular','bold'].map(async style=>{const r=await fetch('/brand/fonts/jp-report-'+style+'-v1.ttf');if(!r.ok)throw new Error('The report font could not load. Refresh and try again.');return base64(await r.arrayBuffer())})).catch(e=>{fontPromise=null;throw e}))}
export function reportCell(value,column,timezone='UTC'){
 if(value===null||value===undefined||value==='')return '—'
 if(column?.type==='datetime'){const text=String(value),date=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(text)?text:text+'Z');return Number.isNaN(date.getTime())?text:date.toLocaleString('en-US',{timeZone:timezone,year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'})}
 if(typeof value==='boolean')return value?'Yes':'No'
 if(column?.key==='status'&&value==='accepted')return 'Accepted (delivery unconfirmed)'
 return String(value)
}
const csvCell=value=>{let s=String(value??'');if(/^(?:\s*[=+\-@]|[\t\r\n])/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
export function reportCsv(data){
 const labels=[...new Set(data.sections.flatMap(s=>s.columns.map(c=>c.label)))],rows=[['Section',...labels]]
 for(const section of data.sections)for(const row of section.rows){const values=Object.fromEntries(section.columns.map(c=>[c.label,reportCell(row[c.key],c,data.event.timezone)]));rows.push([section.title,...labels.map(k=>values[k]??'')])}
 return '\uFEFF'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n'
}
export function reportFilename(data,extension){const slug=data.event.name.normalize('NFKD').replace(/[^a-zA-Z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,65).toLowerCase();return 'festio-juniors-'+slug+'-'+(data.selected_date||'all-dates')+'.'+extension}
export function reportPdf(data,fonts){
 const doc=new jsPDF({orientation:'portrait',unit:'pt',format:'a4',compress:true,putOnlyUsedFonts:true})
 doc.addFileToVFS('JP-Regular.ttf',fonts[0]);doc.addFont('JP-Regular.ttf','JP','normal');doc.addFileToVFS('JP-Bold.ttf',fonts[1]);doc.addFont('JP-Bold.ttf','JP','bold')
 const W=doc.internal.pageSize.getWidth(),H=doc.internal.pageSize.getHeight(),M=40,CW=W-M*2,ink=[27,60,48],teal=[28,91,67],muted=[104,128,112]
 const event=juniorEventName(data.event),period=data.selected_date||'All programme dates',when=reportCell(data.generated_at,{type:'datetime'},data.event.timezone)
 doc.setProperties({title:'Junior Platform operations report',author:'Festio',subject:event})
 let y=0,page=0,currentSection='Executive brief'
 function text(value,x,top,size=10,bold=false,color=ink){doc.setFont('JP',bold?'bold':'normal');doc.setFontSize(size);doc.setTextColor(...color);doc.text(Array.isArray(value)?value.map(String):String(value??''),x,top)}
 function wrap(value,width,size=10,bold=false){doc.setFont('JP',bold?'bold':'normal');doc.setFontSize(size);return doc.splitTextToSize(String(value??''),width)}
 function nextPage(){if(page)doc.addPage();page++;doc.setFillColor(252,253,249);doc.rect(0,0,W,H,'F');text('FESTIO JUNIORS',M,29,9,true,teal);text(currentSection,W-M-190,29,8,false,muted);doc.setDrawColor(219,230,216);doc.line(M,43,W-M,43);y=68}
 function ensure(height){if(y+height>H-48)nextPage()}
 function rule(){doc.setDrawColor(224,233,221);doc.line(M,y,W-M,y);y+=18}
 const coverEvent=wrap(event,CW,15,true),coverHeight=Math.max(245,195+coverEvent.length*18)
 nextPage();doc.setFillColor(...ink);doc.rect(0,0,W,coverHeight,'F');text('FESTIO JUNIORS / OPERATIONS',M,39,9,true,[180,213,181]);text('The Junior Platform',M,90,27,true,[255,255,255]);text('operational brief.',M,126,27,true,[255,255,255]);text(coverEvent,M,170,15,true,[225,240,221]);text(period,M,coverHeight-24,10,false,[184,209,184]);y=coverHeight+32
 text('AT A GLANCE',M,y,9,true,teal);y+=20
 const stats=[['Children on roster',data.summary.roster],['At JP now',data.summary.at_jp],['In classrooms',data.summary.in_classroom],['Period drop-offs',data.summary.period_dropoffs],['Period pickups',data.summary.period_pickups],...(data.summary.volunteers_total!==undefined?[['Team on duty',data.summary.volunteers_on_duty]]:[['Children in period',data.summary.period_children]])],gap=12,box=(CW-2*gap)/3
 stats.forEach(([label,value],i)=>{const x=M+(i%3)*(box+gap),top=y+Math.floor(i/3)*88;doc.setFillColor(236,243,232);doc.roundedRect(x,top,box,75,9,9,'F');text(value??0,x+15,top+34,26,true,teal);text(label,x+15,top+57,8,false,muted)});y+=191
 if(data.summary.volunteers_total!==undefined){text(data.summary.volunteers_total+' teachers & volunteers on the team',M,y,11,true,teal);y+=25}
 if(data.classes?.length){text('CLASSROOM SNAPSHOT',M,y,9,true,teal);y+=19;data.classes.slice(0,6).forEach(c=>{const label=wrap(c.label||c.classroom,210,10,true),height=Math.max(23,label.length*13+8);ensure(height);text(label,M,y,10,true);text(c.in_classroom+' in class / '+c.assigned+' assigned',M+220,y,9,false,muted);y+=height});y+=10}
 ensure(105);rule();text('A complete record, ready to share.',M,y,12,true);y+=20
 text(data.sections.length+' report sections / '+data.sections.reduce((n,s)=>n+s.rows.length,0)+' records',M,y,10,false,teal);y+=19
 const note='Live sections show the current recorded position. Activity sections follow the selected period. Contact addresses and restricted desk notes are omitted.'
 text(wrap(note,CW,9),M,y,9,false,muted);y+=44;text('Generated '+when,M,y,8,false,muted)
 if(data.event.practice){y+=18;text('PRACTICE DATA / NOT A LIVE EVENT RECORD',M,y,9,true,[150,102,35])}
 for(const section of data.sections){
  currentSection=section.title
  if(section===data.sections[0])nextPage();else{y+=12;ensure(90)}
  text(wrap(section.title,CW,17,true),M,y,17,true,teal);y+=wrap(section.title,CW,17,true).length*21+2;text(section.rows.length+' records / '+period,M,y,8,false,muted);y+=23
  if(!section.rows.length){text('No records for this period.',M,y,10,false,muted);y+=24;continue}
  const primary=section.columns.find(c=>['child','name','item','title','label','outing'].includes(c.key))||section.columns[0]
  for(const row of section.rows){
   const name=wrap(reportCell(row[primary.key],primary,data.event.timezone),CW-34,12,true),headHeight=Math.max(39,name.length*16+20)
   ensure(headHeight+55);doc.setFillColor(232,240,226);doc.roundedRect(M,y,CW,headHeight,7,7,'F');text(name,M+12,y+20,12,true,ink);y+=headHeight+18
   const fields=section.columns.filter(c=>c!==primary).map(c=>c.label+': '+reportCell(row[c.key],c,data.event.timezone))
   const lines=wrap(fields.join('    /    '),CW-16,9.5);let offset=0
   while(offset<lines.length){ensure(32);const count=Math.min(lines.length-offset,Math.max(1,Math.floor((H-55-y)/12)))
    text(lines.slice(offset,offset+count),M+8,y,9.5,false,ink);y+=count*12+14;offset+=count
    if(offset<lines.length){nextPage();text('Record continued',M,y,9,true,teal);y+=22}
   }
   rule()
  }
 }
 const total=doc.getNumberOfPages();for(let p=1;p<=total;p++){doc.setPage(p);doc.setDrawColor(218,229,214);doc.line(M,H-30,W-M,H-30);text('FESTIO / STAFF OPERATIONAL REPORT'+(data.event.practice?' / PRACTICE':''),M,H-15,7,false,muted);text(p+' / '+total,W-M-38,H-15,7,false,muted)}
 return new File([doc.output('arraybuffer')],reportFilename(data,'pdf'),{type:'application/pdf'})
}
export function downloadReport(file){const url=URL.createObjectURL(file),a=document.createElement('a');a.href=url;a.download=file.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000)}
