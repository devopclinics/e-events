import test from 'node:test'
import assert from 'node:assert/strict'
import {prepareEditor,toggleEditorPerson,editorRows,resizeScheduleRow} from '../src/utils/juniorScheduleEditing.js'
import {classroomPods,dutyRole,splitStaff} from '../src/utils/juniorScheduleCalendar.js'
const people=[{event_user_id:'t',name:'Teacher One',email:'t@example.com',staff_type:'teacher'},{event_user_id:'v',name:'Volunteer One',email:'v@example.com',staff_type:'volunteer'}]
const row=(extra={})=>({row_id:'r',date:'2026-12-25',start:'08:00',end:'10:00',timezone:'UTC',task:'Classroom coverage',classroom:'Room A',staff:'',required_staff:'2',...extra})
test('role editor normalizes saved names and splits Lead and Support into durable rows without losing vacancies',()=>{
 let editor=prepareEditor(row({staff:'Teacher One;t@example.com',required_leads:'1',required_support:'2'}),people)
 assert.equal(editor.staff,'t@example.com');editor=toggleEditorPerson(editor,people[1].email,'support',people)
 const result=editorRows(editor,people,()=> 'support-row');assert.equal(result.rows.length,2)
 assert.equal(result.rows[0].duty_role,'lead');assert.equal(result.rows[0].staff,people[0].email)
 assert.equal(result.rows[1].duty_role,'support');assert.equal(result.rows[1].required_staff,'2');assert.equal(result.rows[1].staff,people[1].email)
 assert.ok(!('_roles' in result.rows[0]))
})
test('staff can switch roles without being duplicated; classroom Lead requires a teacher',()=>{
 let editor=prepareEditor(row({staff:people[0].email}),people);editor=toggleEditorPerson(editor,people[0].email,'support',people)
 assert.equal(splitStaff(editor.staff).length,1);assert.equal(editorRows(editor,people).rows[0].duty_role,'support')
 editor=toggleEditorPerson(editor,people[1].email,'lead',people);assert.match(editorRows(editor,people).error,/not listed as a teacher/)
 assert.equal(dutyRole({task:'Classroom coverage',classroom:'Room A',duty_role:'support'},people[0]),'support')
})
test('task and floater assignments both survive saving a task with multiple roles',()=>{
 let e=prepareEditor(row({classroom:'',required_staff:'2'}),people);e=toggleEditorPerson(e,people[0].email,'task',people);e=toggleEditorPerson(e,people[1].email,'floater',people)
 const result=editorRows(e,people,()=> 'floater');assert.equal(result.rows.length,2);assert.deepEqual(result.rows.map(r=>r.duty_role),['task','floater']);assert.equal(result.rows.flatMap(r=>splitStaff(r.staff)).length,2)
})
test('resizing a combined pod updates its boundary source rows and preserves identities and internal handovers',()=>{
 const rows=[row({row_id:'a',end:'09:00',staff:people[0].email}),row({row_id:'b',start:'09:00',staff:people[0].email})],before=JSON.stringify(rows),pod=classroomPods(rows,people)[0]
 const result=resizeScheduleRow(rows,pod,'end',29,people);assert.equal(result.rows[0].end,'09:00');assert.equal(result.rows[1].end,'10:30');assert.equal(result.rows[1].row_id,'b');assert.equal(JSON.stringify(rows),before)
 assert.ok(resizeScheduleRow(rows,pod,'end',-90,people).error)
})
test('resizing snaps to 15 minutes, rejects overlap and invalid duration, and handles midnight',()=>{
 const a=row({staff:people[0].email}),busy=row({row_id:'busy',start:'10:15',end:'11:00',staff:people[0].email})
 assert.match(resizeScheduleRow([a,busy],a,'end',30,people).error,/overlapping/)
 assert.ok(resizeScheduleRow([a],a,'start',120,people).error);assert.ok(resizeScheduleRow([a],a,'end',900,people).error)
 const night=row({start:'23:00',end:'01:00'});assert.equal(resizeScheduleRow([night],night,'end',15,people).rows[0].end,'01:15')
})

test('resizing one person separates their duration without changing their teammates',()=>{
 const original=row({staff:'t@example.com;v@example.com',required_staff:'2',required_leads:'1',required_support:'1'}),personal={...original,_person:people[1],staff:people[1].email}
 const result=resizeScheduleRow([original],personal,'end',30,people,()=> 'personal')
 assert.equal(result.rows.length,2);assert.equal(result.rows[0].end,'10:00');assert.equal(result.rows[0].staff,people[0].email);assert.equal(result.rows[0].required_staff,'1');assert.equal(result.rows[0].required_support,'0')
 assert.equal(result.rows[1].end,'10:30');assert.equal(result.rows[1].staff,people[1].email);assert.equal(result.rows[1].duty_role,'support')
})

test('deleting a combined classroom card removes every source row but keeps other tasks',async()=>{
 const {deleteScheduleCard}=await import('../src/utils/juniorScheduleEditing.js')
 const rows=[row({row_id:'a',end:'09:00',staff:people[0].email}),row({row_id:'b',start:'09:00',staff:people[0].email}),row({row_id:'other',classroom:'',task:'Reception',staff:people[1].email})],before=JSON.stringify(rows)
 const pod=classroomPods(rows,people).find(r=>r._pod);assert.deepEqual(deleteScheduleCard(rows,pod,people).map(r=>r.row_id),['other']);assert.equal(JSON.stringify(rows),before)
})
test('deleting a person card preserves teammates and unfilled positions',async()=>{
 const {deleteScheduleCard}=await import('../src/utils/juniorScheduleEditing.js')
 const source=row({staff:'t@example.com;v@example.com',required_staff:'3',required_leads:'1',required_support:'2'}),personal={...source,_person:people[1]}
 const remaining=deleteScheduleCard([source],personal,people);assert.equal(remaining.length,1);assert.equal(remaining[0].staff,'t@example.com');assert.equal(remaining[0].required_staff,'2');assert.equal(remaining[0].required_support,'1')
 assert.deepEqual(deleteScheduleCard([row({required_staff:'1',staff:'v@example.com'})],{...row(),_person:people[1]},people),[])
})
