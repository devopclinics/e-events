import test from 'node:test'
import assert from 'node:assert/strict'
import {agendaRows,agendaGroups} from '../src/utils/juniorPersonAgenda.js'
test('12-hour times sort chronologically and group by event-local day',()=>{
 const rows=['10:00am','8:00am','9:00am'].map((start,i)=>({row_id:String(i),date:'2026-12-25',start,end:'11:00am',timezone:'America/Indiana/Indianapolis',task:'Coverage',classroom:'Group B'}));const agenda=agendaRows(rows,'America/Indiana/Indianapolis',true)
 assert.deepEqual(agenda.map(r=>r.id),['1','2','0']);assert.equal(agendaGroups(agenda).length,1);assert.match(agenda[0].time,/8:00 AM/)
})
test('UTC shifts group on the correct local day and preserve room',()=>{
 const rows=[{id:'night',starts_at:'2026-12-26T01:00:00Z',ends_at:'2026-12-26T03:00:00Z',station:'Storage duty',plan:{classroom:'Sensory Room/ Storage Room'}}];const agenda=agendaRows(rows,'America/Indiana/Indianapolis');assert.equal(agenda[0].day,'2026-12-25');assert.equal(agenda[0].room,'Sensory Room/ Storage Room');assert.match(agenda[0].time,/8:00 PM/)
})
