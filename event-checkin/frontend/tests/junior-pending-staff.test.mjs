import * as staffSearch from '../src/utils/juniorStaffSearch.mjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const require=createRequire(import.meta.url),module={exports:{}}
runInNewContext(transformSync(readFileSync('src/components/JuniorPendingStaff.jsx','utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module,exports:module.exports,crypto:globalThis.crypto,require:n=>n==='react'?React:n==='../utils/juniorStaffSearch.mjs'?staffSearch:require(n)})
const Component=module.exports.default,text=n=>typeof n==='string'?n:Array.isArray(n)?n.map(text).join(''):n?.children?text(n.children):''
const button=(t,label)=>t.root.findAllByType('button').find(b=>text(b.children)===label)
const input=(t,label)=>t.root.findByProps({'aria-label':label})
test('phone-only draft can be added without inventing a name or email',async()=>{
 let tree;const writes=[];await act(async()=>{tree=create(React.createElement(Component,{canManage:true,call:async(...args)=>{writes.push(args);return {pending_ids:['draft1']}},onChanged:async()=>{}}))})
 await act(async()=>button(tree,'Add pending staff').props.onClick());await act(async()=>input(tree,'Pending staff phone').props.onChange({target:{value:'+12025550146'}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.equal(writes[0][0],'/team/pending');assert.equal(writes[0][1],'POST');assert.equal(writes[0][2].rows[0].name,'');assert.equal(writes[0][2].rows[0].phone,'+12025550146');assert.equal(writes[0][2].rows[0].email,undefined);await act(async()=>tree.unmount())
})
test('contact edit preserves version and shows rejection without losing the name',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{canManage:true,rows:[{id:'p1',version:1,name:'Pending Name',phone:null,role:'volunteer',staff_type:'volunteer'}],call:async()=>{throw Error('Email already belongs to another team member')},onChanged:async()=>{}}))})
 await act(async()=>button(tree,'Edit contact details').props.onClick());await act(async()=>input(tree,'Pending staff email').props.onChange({target:{value:'existing@example.com'}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));assert.match(text(tree.root.findByProps({role:'alert'}).children),/already belongs/);assert.equal(input(tree,'Pending staff name').props.value,'Pending Name');await act(async()=>tree.unmount())
})
test('pending roster is readable without exposing edit or invitation actions to viewers',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{canManage:false,rows:[{id:'p1',name:'',phone:'+12025550146',role:'volunteer',staff_type:'volunteer'}]}))});assert.match(text(tree.toJSON()),/Name pending/);assert.equal(tree.root.findAllByType('button').length,0);assert.equal(tree.root.findAllByType('input').length,0);await act(async()=>tree.unmount())
})
