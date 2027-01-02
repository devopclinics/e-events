import test from 'node:test'
import assert from 'node:assert/strict'
import { programAgenda } from './programAgenda.mjs'
const session = (id, start, end, extra = {}) => ({source_step_id:id,title:id, starts_at:`2027-01-02T${start}:00-06:00`,ends_at:`2027-01-02T${end}:00-06:00`,timezone:'America/Chicago',...extra})
const items=[session('break','12:40','13:40',{description:'Zuhr jama‘ah at 12:50pm.'}),session('third','13:45','15:20'),session('asr','15:20','15:45')]
test('current break preserves prayer note and event-local time',()=>{const a=programAgenda(items,'',Date.parse('2027-01-02T18:50:00Z'));assert.equal(a[0].live,true);assert.match(a[0].description,/12:50pm/);assert.match(a[0].time,/12:40/);assert.equal(a[1].upcoming,true)})
test('gap selects upcoming session without labelling it live',()=>{const a=programAgenda(items,'',Date.parse('2027-01-02T19:42:00Z'));assert.equal(a[0].title,'third');assert.equal(a[0].live,false);assert.equal(a[0].upcoming,true)})
test('sorts input, excludes invalid starts, and respects pinned session',()=>{const unsorted=[items[2],{starts_at:'invalid'},items[1],items[0]];assert.equal(programAgenda(unsorted,'third',Date.parse('2027-01-02T18:50:00Z'))[0].title,'third')})
test('completed programme is not presented as next',()=>assert.deepEqual(programAgenda(items,'',Date.parse('2027-01-03T00:00:00Z')),[]))

import {programmeFocus} from './programAgenda.mjs'
test('focus centres the scheduled current session between chronological neighbours',()=>{const f=programmeFocus(items,'',Date.parse('2027-01-02T20:00:00Z'));assert.equal(f.previous.title,'break');assert.equal(f.current.title,'third');assert.equal(f.next.title,'asr');assert.equal(f.mode,'live')})
test('manual selection remains centred even before its scheduled start',()=>{const f=programmeFocus(items,'third',Date.parse('2027-01-02T10:00:00Z'));assert.equal(f.current.title,'third');assert.equal(f.previous.title,'break');assert.equal(f.mode,'manual');assert.equal(f.current.live,false)})
test('first item, transition gap and completed programme are explicit',()=>{const first=programmeFocus(items,'',Date.parse('2027-01-02T10:00:00Z'));assert.equal(first.previous,null);assert.equal(first.mode,'before');const gap=programmeFocus(items,'',Date.parse('2027-01-02T19:42:00Z'));assert.equal(gap.current,null);assert.equal(gap.mode,'gap');assert.equal(gap.next.title,'third');const end=programmeFocus(items,'',Date.parse('2027-01-03T00:00:00Z'));assert.equal(end.next,null);assert.equal(end.current.title,'asr');assert.equal(end.mode,'complete')})
