import test from 'node:test'
import assert from 'node:assert/strict'
import {eventClock,liveAppliedCard} from '../src/utils/juniorCalendarLive.js'
const people=[{event_user_id:'a',email:'a@example.com',name:'Amina'}]
const row={row_id:'r',date:'2026-12-25',start:'08:00',end:'09:00',timezone:'America/Indiana/Indianapolis',task:'Coverage',classroom:'Group A',staff:'a@example.com'}
const shift={id:'s',event_user_id:'a',enabled:true,station:'Coverage',plan:{classroom:'Group A'},starts_at:'2026-12-25T13:00:00Z',ends_at:'2026-12-25T14:00:00Z'}
const applied={'r:a':{id:'s'}}
test('event clock follows the event timezone across midnight and tolerates invalid configuration',()=>{assert.deepEqual(eventClock('America/Indiana/Indianapolis',Date.parse('2026-12-26T01:15:30Z')),{today:'2026-12-25',minutes:1215.5});assert.equal(eventClock('invalid-zone',Date.parse('2026-12-25T13:00:00Z')).minutes,780)})
test('only matching applied shifts become live within an inclusive start and exclusive end',()=>{for(const now of ['2026-12-25T13:00:00Z','2026-12-25T13:30:00Z'])assert(liveAppliedCard(row,[shift],applied,people,Date.parse(now)));assert(!liveAppliedCard(row,[shift],applied,people,Date.parse('2026-12-25T14:00:00Z')));assert(!liveAppliedCard(row,[shift],{},people,Date.parse('2026-12-25T13:30:00Z')))})
test('edited draft, removed staff, disabled or finished shifts never appear as current applied work',()=>{const now=Date.parse('2026-12-25T13:30:00Z');for(const changed of [{...row,start:'07:00'},{...row,task:'Changed draft'},{...row,staff:''},{...row,classroom:'Other'}])assert(!liveAppliedCard(changed,[shift],applied,people,now));for(const changed of [{...shift,enabled:false},{...shift,checked_out_at:'2026-12-25T13:10:00Z'}])assert(!liveAppliedCard(row,[changed],applied,people,now));assert(liveAppliedCard({_sourceRows:[row]},[shift],applied,people,now))})
