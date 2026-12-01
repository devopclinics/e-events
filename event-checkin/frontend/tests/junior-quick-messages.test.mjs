import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import {fillMessage} from '../src/components/juniorQuickMessages.mjs'
const req=createRequire(import.meta.url),mod={exports:{}}
const Parent=props=>React.createElement('parent-composer',props)
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorSingleChildMessages.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,RegExp,require:n=>n==='react'?React:n==='./JuniorParentAttention'?{__esModule:true,default:Parent}:n==='./juniorQuickMessages.mjs'?{fillMessage}:n.endsWith('.css')?{}:req(n)})
const Component=mod.exports.default
const greeting='Asalamu alaykum. We kindly request that you make your way to the Junior Platform to check in with us regarding your child. Thank you!'
const defaults=[{id:'parent-attention',audience:'parent',title:'Parent attention',subject:'Please come',body:greeting},{id:'parent-pickup',audience:'parent',title:'Pickup',subject:'Pickup',body:'Please collect {{child_name}} at {{event_name}}.'},{id:'rotation',audience:'volunteer',title:'Resume rotation',subject:'Resume your rotation',body:'Please report to {{station}} at {{time}} for {{event_name}}.'}]
const text=n=>typeof n==='string'?n:(n.children||[]).map(text).join('')
const label=(tree,name)=>tree.root.findAllByType('label').find(n=>text(n).startsWith(name))
const button=(tree,name)=>tree.root.findAllByType('button').find(n=>text(n)===name)
async function render(props={},options={}) {
 const calls=[];let tree
 const call=async(path,method,body)=>{
  calls.push({path,method,body})
  if(path==='/message-templates'&&method==='POST')return body
  if(path==='/message-templates')return {audiences:['parent','volunteer'],templates:defaults,can_save:options.can_save??true}
  if(path==='/team')return {people:[{event_user_id:'v1',name:'Amina',email:'amina@example.com',active:true},{event_user_id:'v2',name:'Musa',email:'musa@example.com',active:true}]}
  if(path==='/team/message')return options.send?options.send(body):{messages:[{id:'m1',status:'paused'}]}
 }
 await act(async()=>{tree=create(React.createElement(Component,{call,children:[{id:'c1',name:'Example Child',classroom:'Room A',location:'classroom'}],eventName:'Example Event',config:{practice_mode:true},...props}))})
 return {tree,calls}
}
test('volunteer rotation requires details and review, then sends only selected recipients once',async()=>{
 const {tree,calls}=await render({initialVolunteerIds:['v1']})
 assert.equal(label(tree,'Who is this for?').findByType('select').props.value,'volunteer')
 assert.equal(button(tree,'Review message').props.disabled,true)
 await act(async()=>label(tree,'Station / classroom').findByType('input').props.onChange({target:{value:'Room A'}}))
 await act(async()=>label(tree,'Rotation / meeting time').findByType('input').props.onChange({target:{value:'2 PM'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 assert.equal(calls.filter(c=>c.method==='POST').length,0)
 assert.ok(text(tree.root.findByType('pre')).includes('Room A at 2 PM for Example Event'))
 assert.ok(!text(tree.root.findByType('pre')).includes('{{'))
 await act(async()=>button(tree,'Record practice message').props.onClick())
 const sent=calls.find(c=>c.path==='/team/message')
 assert.deepEqual(Array.from(sent.body.event_user_ids),['v1']);assert.equal(sent.body.body,'Please report to Room A at 2 PM for Example Event.')
 assert.ok(text(tree.root).includes('No volunteer was contacted'))
 await act(async()=>tree.unmount())
})
test('saved copies persist to the library without sending, and ordinary staff cannot save',async()=>{
 const {tree,calls}=await render()
 await act(async()=>label(tree,'Saved message name').findByType('input').props.onChange({target:{value:'Our reusable reminder'}}))
 await act(async()=>button(tree,'Save a new copy').props.onClick())
 assert.equal(calls.filter(c=>c.method==='POST').length,1);assert.equal(calls.find(c=>c.method==='POST').path,'/message-templates')
 assert.ok(label(tree,'Saved message').findByType('select').findAllByType('option').some(n=>text(n)==='Our reusable reminder'))
 await act(async()=>tree.unmount())
 const staff=await render({}, {can_save:false});assert.equal(button(staff.tree,'Save a new copy'),undefined);await act(async()=>staff.tree.unmount())
})
test('parent picker preserves default message and forwards custom text to the verified-guardian flow',async()=>{
 const {tree,calls}=await render()
 assert.equal(label(tree,'Message').findByType('textarea').props.value,greeting)
 await act(async()=>label(tree,'Find the child').findByType('input').props.onChange({target:{value:'Example'}}))
 await act(async()=>tree.root.findByProps({name:'message-child'}).props.onChange())
 await act(async()=>label(tree,'Saved message').findByType('select').props.onChange({target:{value:'parent-pickup'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const parent=tree.root.findByType('parent-composer');assert.equal(parent.props.child.id,'c1');assert.equal(parent.props.initialMessage,'Please collect {{child_name}} at Example Event.')
 assert.equal(calls.filter(c=>c.method==='POST').length,0)
 await act(async()=>tree.unmount())
})
test('view-only access cannot save or send, and unresolved fields stay visible',async()=>{
 const {tree,calls}=await render({initialVolunteerIds:['v1'],config:{practice_mode:true,read_only:true}})
 assert.equal(button(tree,'Save a new copy').props.disabled,true)
 assert.equal(button(tree,'Review message').props.disabled,true)
 await act(async()=>button(tree,'Save a new copy').props.onClick())
 assert.equal(calls.filter(c=>c.method==='POST').length,0)
 assert.equal(fillMessage('At {{station}} at {{time}}',{station:'Room A'}),'At Room A at {{time}}')
 await act(async()=>tree.unmount())
})
