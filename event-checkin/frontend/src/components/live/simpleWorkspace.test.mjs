import {test} from 'node:test'
import assert from 'node:assert/strict'
import {blankDraft,draftPayload,dateTimeToISO,localDateTime,outputPatch} from './simpleWorkspace.mjs'
test('unfinished questions remain saveable drafts',()=>{const d=draftPayload({...blankDraft('during','America/Chicago'),title:'Later'});assert.equal(d.prompt,'');assert.deepEqual(d.options,['','']);assert.equal(d.opens_at,null)})
test('event timezone conversion does not use device timezone',()=>{assert.equal(dateTimeToISO('2027-01-02T09:00','America/Chicago'),'2027-01-02T15:00:00.000Z');assert.equal(localDateTime('2027-01-02T15:00:00Z','America/Chicago'),'2027-01-02T09:00')})
test('ambiguous and missing daylight saving wall times are rejected',()=>{assert.throws(()=>dateTimeToISO('2027-03-14T02:30','America/Chicago'),/does not exist/);assert.throws(()=>dateTimeToISO('2027-11-07T01:30','America/Chicago'),/occurs twice/)})
test('manual projector commands disable automated following',()=>{const patch=outputPatch({id:'a',title:'Question',questions:[{id:'q',status:'active'}]},'results','Lab');assert.equal(patch.assigned_activity_id,'a');assert.equal(patch.settings.follow_activity,false);assert.equal(patch.settings.auto_follow_program,false);assert.equal(patch.settings.results_question_id,'q');const welcome=outputPatch({id:'a'},'welcome','Lab');assert.equal(welcome.assigned_activity_id,null)})
