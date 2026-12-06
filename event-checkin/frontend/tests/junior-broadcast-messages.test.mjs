import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import {fillMessage} from '../src/components/juniorQuickMessages.mjs'
import {juniorCan} from '../src/utils/juniorPermissions.js'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorBroadcastMessages.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,require:n=>n==='react'?React:n==='../utils/juniorPermissions'?{juniorCan}:n==='./juniorQuickMessages.mjs'?{fillMessage}:n==='./JuniorBroadcastHistory'?{__esModule:true,default:()=>null}:n.endsWith('.css')?{}:req(n)})
const Component=mod.exports.default
const people=[{id:'one',name:'First parent',children:['Child One'],email:'a***@example.com',phone:'+12025550146',blockers:{email:null,sms:null,whatsapp:null}},{id:'two',name:'Second parent',children:['Child Two'],email:'b***@example.com',phone:'+12025550147',blockers:{email:null,sms:null,whatsapp:null}}]
const text=n=>typeof n==='string'?n:(n.children||[]).map(text).join('')
const label=(tree,name)=>tree.root.findAllByType('label').find(n=>text(n).startsWith(name))
const button=(tree,name)=>tree.root.findAllByType('button').find(n=>text(n)===name)
async function render(extra={}){
 const calls=[];let tree
 const call=async(path,method,body)=>{
  calls.push({path,method,body})
  if(path==='/message-templates')return {can_save:true,templates:[{id:'parent',title:'Parent update',audience:'parent',body:'Hello {{child_name}}.',subject:'Update'},{id:'volunteer',title:'Volunteer update',audience:'volunteer',body:'Please resume your rotation.',subject:'Rotation'}]}
  if(path.startsWith('/broadcasts/options'))return {people,whatsapp_templates:[{ref:'approved:template',name:'Approved update',body:'Approved {{parent_name}}',variables:['parent_name']}]}
  if(path==='/broadcasts/preview')return {people_count:body.scope==='all'?2:body.recipient_ids.length,preview_token:'a'.repeat(64),delivery_count:1,deliveries:[{channel:body.channels[0],recipient_name:'First parent',recipient:'a***@example.com',body:'Reviewed wording',subject:body.subject}],skipped:extra.skips?[{name:'Second parent',channel:'sms',reason:'Permission missing'}]:[]}
  if(path==='/broadcasts/send')return {delivery_count:1,status:'paused'}
  if(path==='/broadcasts/volunteer-permissions')return {updated:Object.keys(body.phones).length}
 }
 await act(async()=>{tree=create(React.createElement(Component,{call,eventName:'Example',initialParentIds:extra.initialParentIds,initialVolunteerIds:extra.initialVolunteerIds,childId:extra.childId,config:{practice_mode:true,permissions:['messages','volunteers'],...extra.config}}))})
 return {tree,calls}
}
test('everyone and channels are explicit, preview sends nothing, and skipped deliveries require acknowledgement',async()=>{
 const {tree,calls}=await render({skips:true})
 for(const c of ['Email','SMS'])assert.equal(label(tree,c).findByType('input').props.checked,true)
 await act(async()=>label(tree,'Everyone').findByType('input').props.onChange())
 await act(async()=>label(tree,'SMS').findByType('input').props.onChange())
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const preview=calls.find(c=>c.path==='/broadcasts/preview')
 assert.equal(preview.body.scope,'all');assert.equal(preview.body.recipient_ids.length,0);assert.deepEqual(Array.from(preview.body.channels),['email'])
 assert.equal(calls.filter(c=>c.path==='/broadcasts/send').length,0)
 assert.equal(button(tree,'Record 1 practice deliveries').props.disabled,true)
 await act(async()=>label(tree,'I reviewed the skipped').findByType('input').props.onChange({target:{checked:true}}))
 await act(async()=>button(tree,'Record 1 practice deliveries').props.onClick())
 assert.equal(calls.find(c=>c.path==='/broadcasts/send').body.acknowledge_skips,true)
 await act(async()=>tree.unmount())
})
test('selected multiple recipients survive search and do not become everyone',async()=>{
 const {tree,calls}=await render()
 await act(async()=>button(tree,'Select visible people').props.onClick())
 await act(async()=>label(tree,'Find recipients').findByType('input').props.onChange({target:{value:'First'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const sent=calls.find(c=>c.path==='/broadcasts/preview').body
 assert.equal(sent.scope,'selected');assert.deepEqual(Array.from(sent.recipient_ids),['one','two'])
 await act(async()=>tree.unmount())
})
test('WhatsApp requires approved wording and is selectable for parents and volunteers',async()=>{
 const {tree,calls}=await render()
 await act(async()=>tree.root.findByProps({'aria-label':'Who is this for?'}).props.onChange({target:{value:'volunteer'}}))
 await act(async()=>label(tree,'WhatsApp').findByType('input').props.onChange())
 await act(async()=>label(tree,'Everyone').findByType('input').props.onChange())
 assert.equal(button(tree,'Review recipients & channels').props.disabled,true)
 await act(async()=>tree.root.findByProps({'aria-label':'Approved WhatsApp template'}).props.onChange({target:{value:'approved:template'}}))
 assert.equal(button(tree,'Review recipients & channels').props.disabled,false)
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const p=calls.find(c=>c.path==='/broadcasts/preview').body
 assert.equal(p.audience,'volunteer');assert.ok(p.channels.includes('whatsapp'));assert.equal(p.whatsapp_template_ref,'approved:template')
 await act(async()=>tree.unmount())
})
test('volunteer phone permission requires an explicit confirmation for selected current phones',async()=>{
 const {tree,calls}=await render()
 await act(async()=>tree.root.findByProps({'aria-label':'Who is this for?'}).props.onChange({target:{value:'volunteer'}}))
 await act(async()=>label(tree,'Everyone').findByType('input').props.onChange())
 assert.equal(button(tree,'Save selected phone permissions').props.disabled,true)
 await act(async()=>label(tree,'SMS permitted').findByType('input').props.onChange())
 await act(async()=>label(tree,'I confirmed these phone').findByType('input').props.onChange({target:{checked:true}}))
 await act(async()=>button(tree,'Save selected phone permissions').props.onClick())
 const p=calls.find(c=>c.path==='/broadcasts/volunteer-permissions').body
 assert.equal(p.confirmed_permission,true);assert.deepEqual(Array.from(p.channels),['sms']);assert.equal(Object.keys(p.phones).length,2)
 assert.equal(calls.filter(c=>c.path==='/broadcasts/send').length,0)
 await act(async()=>tree.unmount())
})

test('A child guardian shortcut preselects that parent without selecting everyone or sending',async()=>{const{tree,calls}=await render({initialParentIds:['one']});assert.equal(tree.root.findByProps({'aria-label':'Who is this for?'}).props.value,'parent');await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));const preview=calls.find(c=>c.path==='/broadcasts/preview');assert.equal(preview.body.scope,'selected');assert.deepEqual(Array.from(preview.body.recipient_ids),['one']);assert.equal(calls.some(c=>c.path==='/broadcasts/send'),false);await act(async()=>tree.unmount())})
test('A revoked guardian shortcut does not silently target another person or everyone',async()=>{const{tree,calls}=await render({initialParentIds:['missing']});assert.equal(button(tree,'Review recipients & channels').props.disabled,true);assert.equal(calls.some(c=>c.path==='/broadcasts/send'||c.path==='/broadcasts/preview'),false);await act(async()=>tree.unmount())})

test('Child guardian messages scope both recipient loading and the reviewed payload to that child',async()=>{const{tree,calls}=await render({initialParentIds:['one'],childId:'child-one'});assert.ok(calls.some(c=>c.path==='/broadcasts/options?audience=parent&child_id=child-one'));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.equal(calls.find(c=>c.path==='/broadcasts/preview').body.child_id,'child-one');await act(async()=>tree.unmount())})
test('uploaded list uses phone channels, permission and review without creating contacts',async()=>{
 const {tree,calls}=await render()
 await act(async()=>label(tree,'Who is this for?').findByType('select').props.onChange({target:{value:'uploaded'}}))
 assert.equal(label(tree,'Email subject'),undefined)
 await act(async()=>label(tree,'Phone list').findByType('textarea').props.onChange({target:{value:'Phone\n(301) 703-6003'}}))
 await act(async()=>label(tree,'Email / SMS message').findByType('textarea').props.onChange({target:{value:'Please join us.'}}))
 assert.equal(button(tree,'Review recipients & channels').props.disabled,true)
 await act(async()=>label(tree,'I have permission').findByType('input').props.onChange({target:{checked:true}}))
 assert.equal(button(tree,'Review recipients & channels').props.disabled,false)
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const review=calls.find(c=>c.path==='/broadcasts/preview')
 assert.equal(review.body.audience,'uploaded');assert.equal(review.body.phone_permission_confirmed,true)
 assert.deepEqual(Array.from(review.body.channels),['sms'])
 assert.equal(review.body.recipient_text,'Phone\n(301) 703-6003')
 assert.equal(calls.some(c=>c.path==='/broadcasts/send'),false)
 await act(async()=>tree.unmount())
})
