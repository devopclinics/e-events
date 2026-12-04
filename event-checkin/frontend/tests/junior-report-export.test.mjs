import test from 'node:test'
import assert from 'node:assert/strict'
import {reportCsv,reportCell,reportFilename} from '../src/components/juniorReportExport.mjs'
const data={event:{name:'NCNMO / Practice',timezone:'America/Chicago'},selected_date:null,sections:[{title:'Roster',columns:[{key:'name',label:'Child'},{key:'time',label:'Recorded at',type:'datetime'}],rows:[{name:'Ṣọlá, Yusuf',time:'2026-12-04T01:30:00Z'},{name:' =HYPERLINK("bad")',time:null}]}]}
test('CSV preserves Unicode, quotes and local times, and blocks spreadsheet formulas',()=>{const csv=reportCsv(data);assert.ok(csv.startsWith('\uFEFF'));assert.match(csv,/Ṣọlá, Yusuf/);assert.match(csv,/Dec 3, 2026/);assert.match(csv,/7:30/);assert.ok(csv.includes("' =HYPERLINK("));assert.ok(csv.includes('""bad""'))})
test('CSV exports every record beyond the visible table page',()=>{const d={...data,sections:[{...data.sections[0],rows:Array.from({length:451},(_,i)=>({name:'Child '+i}))}]};const csv=reportCsv(d);assert.match(csv,/Child 0/);assert.match(csv,/Child 450/);assert.equal(csv.split('\r\n').length,453)})
test('Accepted remains delivery-unconfirmed and export filenames are safe',()=>{assert.equal(reportCell('accepted',{key:'status'}),'Accepted (delivery unconfirmed)');assert.equal(reportFilename(data,'pdf'),'festio-juniors-ncnmo-practice-all-dates.pdf')})
