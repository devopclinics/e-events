import test from 'node:test'
import assert from 'node:assert/strict'
import {careAnswer,careRows,filterCareRows,careAttendance,careCsv,carePrintHtml} from '../src/utils/juniorCareNeeds.mjs'
const child=(id,more={})=>({id,name:'Sample '+id,classroom:'Room A',location:'classroom',allergy:false,accommodation:false,...more})
test('negative registration provenance and unknown answers do not become care needs',()=>{
 for(const note of ['None','No','N/A','NA','none known','no special accommodations','Unknown','Not sure',''])assert.equal(careRows([child('a',{allergy_notes:`Source registration: ${note}. Not verified by on-site screening.`})],'allergy').length,0,note)
 assert.equal(careAnswer(null),null)
})
test('flagged needs remain visible after clearance and without notes',()=>{
 const rows=careRows([child('a',{allergy:true,allergy_cleared:true}),child('b',{allergy:true,allergy_notes:'None'})],'allergy');assert.equal(rows.length,2);assert.equal(rows[0].careReview,'reviewed');assert.equal(rows[0].careNote,'Details not recorded');assert.equal(rows[1].careReview,'pending')
})
test('notes with a false or missing flag require clarification',()=>{
 for(const flag of [false,null,undefined]){const [r]=careRows([child('a',{allergy:flag,allergy_notes:'Reported in source registration, pending guardian and screening review: Dust'})],'allergy');assert.equal(r.careReview,'conflict');assert.equal(r.careNote,'Dust');assert.equal(r.careSource,'Registration note')}
})
test('accommodation category and filters do not mix with allergy records',()=>{
 const kids=[child('a',{allergy:true}),child('b',{accommodation:true,accommodation_cleared:true,accommodation_notes:'Quiet space'}),child('c',{classroom:'Room B',accommodation_notes:'Step-free access',location:'released'})],rows=careRows(kids,'accommodation');assert.equal(rows.length,2);assert.deepEqual(filterCareRows(rows,{query:'quiet'}).map(c=>c.id),['b']);assert.deepEqual(filterCareRows(rows,{review:'conflict',presence:'released',classroom:'Room B'}).map(c=>c.id),['c']);assert.equal(careRows(kids,'invalid').length,0)
})
test('previous-day unresolved is never counted as currently at JP or released today',()=>{
 for(const location of ['classroom','released']){const rows=careRows([child('a',{allergy:true,prior_day_unresolved:true,location})],'allergy');assert.equal(filterCareRows(rows,{presence:'onsite'}).length,0);assert.equal(filterCareRows(rows,{presence:'released'}).length,0);assert.equal(filterCareRows(rows,{presence:'unresolved'}).length,1);assert.equal(careAttendance(rows[0]),'Previous day unresolved')}
})
test('CSV neutralizes formula inputs and quotes multiline notes',()=>{
 const rows=careRows([child('a',{name:' =HYPERLINK("unsafe")',allergy:true,allergy_notes:'Dust, pollen\nPeanut'})],'allergy'),csv=careCsv(rows,'allergy');assert.ok(csv.startsWith('\ufeff'));assert.ok(csv.includes('"\' =HYPERLINK(""unsafe"")"'));assert.ok(csv.includes('"Dust, pollen\nPeanut"'))
})
test('print escapes untrusted text and contains only supplied category and rows',()=>{
 const rows=careRows([child('a',{name:'<script>alert(1)</script>',allergy:true,allergy_notes:'<img src=x onerror=alert(1)>'})],'allergy'),html=carePrintHtml(rows,'allergy','<Event>');assert.ok(html.includes('&lt;Event&gt;'));assert.ok(html.includes('&lt;script&gt;'));assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img'));assert.ok(html.includes('Desk review does not mean a need has ended'))
})
