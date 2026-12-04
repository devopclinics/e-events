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
 const doc=new jsPDF({orientation:'landscape',unit:'pt',format:'a4',compress:true,putOnlyUsedFonts:true})
 doc.addFileToVFS('JP-Regular.ttf',fonts[0]);doc.addFont('JP-Regular.ttf','JP','normal');doc.addFileToVFS('JP-Bold.ttf',fonts[1]);doc.addFont('JP-Bold.ttf','JP','bold')
 const W=doc.internal.pageSize.getWidth(),H=doc.internal.pageSize.getHeight(),M=34,CW=W-2*M,teal=[17,108,97],ink=[27,48,56],muted=[81,104,113]
 doc.setProperties({title:'Festio Juniors operational report',author:'Festio',subject:juniorEventName(data.event)})
 const event=juniorEventName(data.event),when=reportCell(data.generated_at,{type:'datetime'},data.event.timezone),period=data.selected_date||'All programme dates';let y=0,page=0
 function text(s,x,top,size=9,bold=false,color=ink){doc.setFont('JP',bold?'bold':'normal');doc.setFontSize(size);doc.setTextColor(...color);doc.text(Array.isArray(s)?s.map(String):String(s??''),x,top)}
 function newPage(){if(page)doc.addPage();page++;doc.setFillColor(...teal);doc.rect(0,0,W,66,'F');text('FESTIO JUNIORS',M,26,11,true,[255,255,255]);text('Operational report',M,48,18,true,[255,255,255]);text(data.event.practice?'PRACTICE DATA':'EVENT OPERATIONS',W-M-150,28,9,true,[216,244,233]);y=86;const lines=doc.splitTextToSize(event,CW-160);text(lines,M,y,11,true);text(period,W-M-155,y,9,false,muted);y+=Math.max(1,lines.length)*13+7;text('Generated '+when+' · '+data.event.timezone,M,y,8,false,muted);y+=22}
 function ensure(height){if(y+height>H-37)newPage()}
 function heading(label,count){ensure(45);text(label+(count===undefined?'':'  ·  '+count+' records'),M,y,12,true,teal);y+=20}
 function table(section){
  if(!section.rows.length){heading(section.title,0);text('No records for this period.',M,y,9,false,muted);y+=22;return}
  const cols=section.columns,width=CW/cols.length,font=cols.length>9?7:8,line=font+3,pad=5
  const wrap=(s,bold=false)=>{doc.setFont('JP',bold?'bold':'normal');doc.setFontSize(font);return doc.splitTextToSize(String(s),width-pad*2)}
  const headers=cols.map(c=>wrap(c.label,true)),headerH=Math.max(...headers.map(v=>v.length))*line+pad*2
  const first=cols.map(c=>wrap(reportCell(section.rows[0][c.key],c,data.event.timezone)));ensure(20+headerH+Math.max(24,Math.max(...first.map(v=>v.length))*line+pad*2));heading(section.title,section.rows.length)
  function header(){ensure(headerH+24);doc.setFillColor(...teal);doc.rect(M,y,CW,headerH,'F');cols.forEach((c,i)=>text(headers[i],M+i*width+pad,y+pad+font,font,true,[255,255,255]));y+=headerH}
  header()
  section.rows.forEach((row,index)=>{const cells=cols.map(c=>wrap(reportCell(row[c.key],c,data.event.timezone))),height=Math.max(...cells.map(v=>v.length))*line+pad*2;if(y+height>H-37){newPage();heading(section.title+' (continued)');header()}
   doc.setFillColor(...(index%2?[255,255,255]:[239,247,245]));doc.rect(M,y,CW,height,'F');cells.forEach((v,i)=>text(v,M+i*width+pad,y+pad+font,font));y+=height})
  y+=21
 }
 newPage();heading('At a glance')
 const stats=[['On JP roster',data.summary.roster],['In classrooms now',data.summary.in_classroom],['At JP now',data.summary.at_jp],['Temporarily away',data.summary.away],['Period drop-offs',data.summary.period_dropoffs],['Period pickups',data.summary.period_pickups]]
 const box=CW/6;stats.forEach(([label,value],i)=>{doc.setFillColor(231,244,239);doc.roundedRect(M+i*box,y,box-8,59,5,5,'F');text(value,M+i*box+10,y+25,20,true,teal);text(label,M+i*box+10,y+45,8,false,muted)});y+=80
 if(data.summary.volunteers_total!==undefined){text('Teachers & volunteers: '+data.summary.volunteers_total+' · On duty now: '+data.summary.volunteers_on_duty+' · Upcoming shifts: '+data.summary.volunteer_upcoming_shifts,M,y,10,true,teal);y+=23}
 text('Live classroom and roster sections show the current position. Activity sections follow the selected period.',M,y,9,false,muted);y+=17;text('Operational records only. Contact addresses and restricted desk notes are omitted.',M,y,8,false,muted);y+=26
 for(const s of data.sections)table(s)
 const total=doc.getNumberOfPages();for(let p=1;p<=total;p++){doc.setPage(p);doc.setDrawColor(202,220,214);doc.line(M,H-27,W-M,H-27);text('Festio · Staff operational report'+(data.event.practice?' · Practice data':''),M,H-14,7,false,muted);text(p+' / '+total,W-M-40,H-14,7,false,muted)}
 return new File([doc.output('arraybuffer')],reportFilename(data,'pdf'),{type:'application/pdf'})
}
export function downloadReport(file){const url=URL.createObjectURL(file),a=document.createElement('a');a.href=url;a.download=file.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000)}
