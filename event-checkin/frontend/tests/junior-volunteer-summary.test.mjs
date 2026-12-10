import test from 'node:test'
import assert from 'node:assert/strict'
import {volunteerSummary} from '../src/components/juniorVolunteerSummary.mjs'
test('Volunteer summary counts unique on-duty people, upcoming and event-local finished shifts',()=>{
 const now=new Date('2026-12-04T01:00:00Z'),s=volunteerSummary([{id:'a',event_user_id:'one',enabled:true,checked_in_at:'2026-12-03T20:00:00Z',ends_at:'2026-12-03T23:00:00Z'},{id:'b',event_user_id:'one',enabled:true,checked_in_at:'2026-12-03T21:00:00Z'},{id:'c',enabled:false,checked_in_at:'2026-12-03T21:00:00Z'},{id:'d',enabled:true,ends_at:'2026-12-04T03:00:00Z'},{id:'e',enabled:true,ends_at:'2026-12-03T23:00:00Z'},{id:'f',enabled:true,checked_out_at:'2026-12-04T00:30:00Z'},{id:'g',enabled:true,checked_out_at:'2026-12-03T03:00:00Z'}],'America/Chicago',now)
 assert.equal(s.onDuty,1);assert.equal(s.upcoming,1);assert.equal(s.finished,1)
})
