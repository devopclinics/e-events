import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {JUNIOR_PERMISSIONS} from '../src/utils/juniorPermissions.js'
const require=createRequire(import.meta.url),module={exports:{}}
const code=transformSync(readFileSync(new URL('../src/components/JuniorVolunteerEntryTable.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code
const childModule={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorPermissionChoices.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:childModule,exports:childModule.exports,require:n=>n==='react'?React:n==='../utils/juniorPermissions'?{JUNIOR_PERMISSIONS}:n.endsWith('.css')?{}:require(n)})
runInNewContext(code,{module,exports:module.exports,crypto:globalThis.crypto,require:n=>n==='react'?React:n==='./JuniorPermissionChoices'?childModule.exports:n.endsWith('.css')?{}:require(n)})
const Component=module.exports.default,text=n=>typeof n==='string'?n:Array.isArray(n)?n.map(text).join(''):n?.children?text(n.children):''
const input=(tree,name)=>tree.root.findAllByType('input').find(i=>i.props['aria-label']===name)
const button=(tree,label)=>tree.root.findAllByType('button').find(b=>text(b.children)===label)
test('Rows save individual contacts, roles and classrooms; empty added rows are ignored',async()=>{
 let tree;const writes=[];await act(async()=>{tree=create(React.createElement(Component,{initialMode:'batch',classrooms:['Room A'],onSave:async(...args)=>{writes.push(args);return true}}))})
 await act(async()=>input(tree,'Volunteer 1 name').props.onChange({target:{value:'Amina'}}));await act(async()=>input(tree,'Volunteer 1 email').props.onChange({target:{value:'amina@example.com'}}));await act(async()=>input(tree,'Volunteer 1 classroom Room A').props.onChange())
 await act(async()=>button(tree,'+ Add another person').props.onClick());await act(async()=>input(tree,'Volunteer 2 name').props.onChange({target:{value:'Musa'}}));await act(async()=>input(tree,'Volunteer 2 email').props.onChange({target:{value:'musa@example.com'}}));await act(async()=>input(tree,'Volunteer 2: Support desks & restricted notes').props.onChange());await act(async()=>button(tree,'+ Add another person').props.onClick())
 await act(async()=>input(tree,'Staff 1 team position Teacher').props.onChange())
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 assert.deepEqual(JSON.parse(JSON.stringify(writes)),[[[{name:'Amina',email:'amina@example.com',phone:null,role:'volunteer',staff_type:'teacher',permissions:['checkin'],classrooms:['Room A']},{name:'Musa',email:'musa@example.com',phone:null,role:'volunteer',staff_type:'volunteer',permissions:['checkin','support'],classrooms:[]}],true]])
 assert.equal(input(tree,'Volunteer 1 name').props.value,'');await act(async()=>tree.unmount())
})
test('Rejected bulk save retains row values and removing a row preserves its neighbour',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{initialMode:'batch',classrooms:[],onSave:async()=>false}))});await act(async()=>input(tree,'Volunteer 1 name').props.onChange({target:{value:'First'}}));await act(async()=>input(tree,'Volunteer 1 email').props.onChange({target:{value:'first@example.com'}}));await act(async()=>button(tree,'+ Add another person').props.onClick());await act(async()=>input(tree,'Volunteer 2 name').props.onChange({target:{value:'Second'}}));await act(async()=>input(tree,'Volunteer 2 email').props.onChange({target:{value:'second@example.com'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.equal(input(tree,'Volunteer 2 name').props.value,'Second')
 await act(async()=>tree.root.findAllByType('button').find(b=>b.props['aria-label']==='Remove volunteer row 1').props.onClick());assert.equal(input(tree,'Volunteer 1 name').props.value,'Second');await act(async()=>tree.unmount())
})
test('Case-insensitive duplicate emails block the batch before any notification is queued',async()=>{
 let tree,writes=0;await act(async()=>{tree=create(React.createElement(Component,{initialMode:'batch',classrooms:[],onSave:async()=>{writes++}}))});await act(async()=>input(tree,'Volunteer 1 email').props.onChange({target:{value:'same@example.com'}}));await act(async()=>button(tree,'+ Add another person').props.onClick());await act(async()=>input(tree,'Volunteer 2 email').props.onChange({target:{value:'SAME@example.com'}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.equal(writes,0);assert.match(text(tree.toJSON()),/only once/);await act(async()=>tree.unmount())
})

test('default staff invite walks through position, contact, assignment and review before submitting',async()=>{
 let tree;const writes=[];await act(async()=>{tree=create(React.createElement(Component,{classrooms:['Room A'],onSave:async(...args)=>{writes.push(args);return true}}))})
 assert.equal(tree.root.findAllByType('table').length,0);assert.equal(input(tree,'Volunteer 1 name'),undefined)
 await act(async()=>input(tree,'Staff 1 team position Teacher').props.onChange());await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 await act(async()=>input(tree,'Volunteer 1 name').props.onChange({target:{value:'Teacher Amina'}}));await act(async()=>input(tree,'Volunteer 1 email').props.onChange({target:{value:'teacher@example.com'}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 await act(async()=>input(tree,'Volunteer 1 classroom Room A').props.onChange());await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 assert.equal(writes.length,0);assert.match(text(tree.toJSON()),/Ready to invite Teacher/);assert.match(text(tree.toJSON()),/teacher@example.com/)
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.equal(writes.length,1);assert.equal(writes[0][0][0].staff_type,'teacher');assert.deepEqual(JSON.parse(JSON.stringify(writes[0][0][0].classrooms)),['Room A']);assert.equal(writes[0][1],true);await act(async()=>tree.unmount())
})

test('specific save error is visible inside the form and retains the contact',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{initialMode:'batch',onSave:async()=>{throw Error('Choose Admin for this account.')}}))})
 await act(async()=>input(tree,'Volunteer 1 name').props.onChange({target:{value:'Demo Teacher'}}));await act(async()=>input(tree,'Volunteer 1 email').props.onChange({target:{value:'demo@example.com'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 assert.equal(tree.root.findByProps({role:'alert'}).children.join(''),'Choose Admin for this account.');assert.equal(input(tree,'Volunteer 1 email').props.value,'demo@example.com');await act(async()=>tree.unmount())
})
