import test from 'node:test'
import assert from 'node:assert/strict'
import {groupGuardianUpdates,isMessageToday} from '../src/components/juniorMessages.mjs'
test('groups channels by the same movement without merging distinct movements or losing recipients',()=>{
 const rows=[{id:'1',movement_id:'m1',channel:'email',recipient:'a@example.com',created_at:'2026-12-01T12:00:00',body:'Arrival'},{id:'2',movement_id:'m1',channel:'sms',created_at:'2026-12-01T12:00:01',body:'Arrival'},{id:'3',movement_id:'m2',channel:'sms',created_at:'2026-12-01T13:00:00',body:'Arrival'}]
 const groups=groupGuardianUpdates(rows);assert.equal(groups.length,2);assert.equal(groups[0].id,'movement:m2');assert.equal(groups[1].deliveries.length,2);assert.equal(groups[1].deliveries[0].recipient,'a@example.com')
})
test('groups attention deliveries separately and preserves legacy records without source ids',()=>{
 const rows=[{id:'1',attention_request_id:'m1',created_at:'2026-12-01T12:00:00'},{id:'2',movement_id:'m1',created_at:'2026-12-01T12:00:00'},{id:'3',created_at:'2026-12-01T12:00:00'},{id:'4',created_at:'2026-12-01T12:00:00'}]
 assert.equal(groupGuardianUpdates(rows).length,4)
})
test('today follows the event timezone across UTC midnight, including naive API timestamps',()=>{
 const now=new Date('2026-12-02T01:00:00Z')
 assert.equal(isMessageToday('2026-12-01T23:00:00','America/Chicago',now),true)
 assert.equal(isMessageToday('2026-12-01T05:00:00','America/Chicago',now),false)
 assert.equal(isMessageToday('2026-12-02T01:00:00Z','Asia/Tokyo',now),true)
 assert.equal(isMessageToday('invalid','UTC',now),false)
})
