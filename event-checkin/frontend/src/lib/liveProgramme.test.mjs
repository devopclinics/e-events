import test from 'node:test'
import assert from 'node:assert/strict'
import {programmeDisplayRequest,programmeEditPayload} from './liveProgramme.mjs'
test('programme routing uses the dedicated endpoint contract',()=>{assert.deepEqual(programmeDisplayRequest('breakfast'),{source_step_id:'breakfast'});assert.deepEqual(programmeDisplayRequest(null),{source_step_id:null})})
test('edits retain revision and convert event-local times',()=>{const data=programmeEditPayload({revision:'v1',title:'Breakfast',start:'2027-01-02T08:30',end:'2027-01-02T09:00',speaker:'',description:'Prayer note'},'America/Chicago');assert.equal(data.starts_at,'2027-01-02T14:30:00.000Z');assert.equal(data.expected_revision,'v1');assert.deepEqual(Object.keys(data).sort(),['description','ends_at','expected_revision','speaker','starts_at','title'])})
