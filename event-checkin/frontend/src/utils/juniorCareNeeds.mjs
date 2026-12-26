export function careAnswer(value){
 if(typeof value==='boolean')return value
 const t=String(value??'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim()
 if(!t||['unknown','not known','maybe','not sure','unsure','tbc','pending','prefer not to say','not provided'].includes(t))return null
 return !['no','false','0','none','none known','no known allergies','no allergies','no known food allergies','na','n a','not applicable','none required','no special needs','no support needs','no special accommodation','no special accommodations','no accommodations needed'].includes(t)
}
export function careNote(value){return String(value??'').trim().replace(/^Source registration:\s*/i,'').replace(/\.\s*Not verified by on-site screening\.?$/i,'').replace(/^Reported in source registration, pending guardian and screening review:\s*/i,'').trim()}
export function careRows(children,kind){
 if(!['allergy','accommodation'].includes(kind))return []
 return children.flatMap(c=>{const raw=String(c[kind+'_notes']??'').trim(),note=careNote(raw),reported=careAnswer(note)===true
 if(c[kind]!==true&&!reported)return []
 return [{...c,careNote:reported?note:'Details not recorded',careSource:/^(Source registration:|Reported in source registration,)/i.test(raw)?'Registration note':'Recorded in JP',careReview:c[kind]===true?(c[kind+'_cleared']===true?'reviewed':'pending'):'conflict'}]
 }).sort((a,b)=>(a.classroom||'').localeCompare(b.classroom||'')||a.name.localeCompare(b.name))
}
export const careReviewLabel=v=>({reviewed:'Desk reviewed',pending:'Awaiting desk review',conflict:'Needs clarification'})[v]||'Needs review'
export const careAttendance=c=>c.prior_day_unresolved?'Previous day unresolved':({not_arrived:'Not arrived',released:'Released',classroom:'In classroom',reception:'At reception',support_desk:'At support desk',clinic:'At clinic',other:'Temporarily away',outing:'On outing'})[c.location]||'Location unconfirmed'
export const careAtJP=c=>!c.prior_day_unresolved&&['reception','support_desk','classroom'].includes(c.location)
export function filterCareRows(rows,{query='',classroom='',presence='',review=''}={}){const q=query.trim().toLowerCase();return rows.filter(c=>(!q||[c.name,c.reference,c.careNote].some(v=>String(v??'').toLowerCase().includes(q)))&&(!classroom||c.classroom===classroom)&&(!presence||(presence==='onsite'?careAtJP(c):presence==='released'?!c.prior_day_unresolved&&c.location==='released':c.prior_day_unresolved))&&(!review||c.careReview===review))}
function exportRows(rows,kind){return [['Junior','Badge ID','Classroom',kind==='allergy'?'Reported allergy':'Accommodation need','Source','Review','Current location'],...rows.map(c=>[c.name,c.reference,c.classroom,c.careNote,c.careSource,careReviewLabel(c.careReview),careAttendance(c)])]}
export function careCsv(rows,kind){return '\ufeff'+exportRows(rows,kind).map(row=>row.map(v=>{let s=String(v??'');if(/^[\s]*[=+@-]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}).join(',')).join('\r\n')}
export function carePrintHtml(rows,kind,eventName){const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const title=kind==='allergy'?'Allergies':'Accommodation';const [heads,...body]=exportRows(rows,kind)
 return `<!doctype html><html lang="en"><meta charset="utf-8"><title>${esc(title)} · ${esc(eventName)}</title><style>body{font:12px/1.5 system-ui;color:#173630;margin:28px}h1{font-size:24px}p{color:#647b73}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:10px 8px;border-bottom:1px solid #ddd;vertical-align:top;overflow-wrap:anywhere}thead{display:table-header-group}tr{break-inside:avoid}@page{size:landscape;margin:12mm}</style><h1>${esc(title)} · Care needs</h1><p>${esc(eventName)} · ${rows.length} juniors · Filtered snapshot · ${esc(new Date().toLocaleString())}</p><table><thead><tr>${heads.map(v=>'<th>'+esc(v)+'</th>').join('')}</tr></thead><tbody>${body.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table><p>Restricted care information. Share only with authorized staff. Desk review does not mean a need has ended. Registration details may require guardian confirmation.</p></html>`
}
