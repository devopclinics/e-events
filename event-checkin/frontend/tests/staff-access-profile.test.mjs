import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {STAFF_FEATURES} from '../src/lib/staffFeatures.js'
const require=createRequire(import.meta.url)
const code=transformSync(readFileSync(new URL('../src/components/StaffAccessProfile.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code
const module={exports:{}}
runInNewContext(code,{module,exports:module.exports,require:n=>n==='../lib/staffFeatures'?{STAFF_FEATURES}:require(n)})
const Page=module.exports.default
const profiles=[{id:'viewer',label:'Viewer',description:'Read only',event_role:'manager',access_level:'view',feature_permissions:{overview:'view'}}]
const member={id:'member',event_role:'staff',access_level:'edit',feature_permissions:{guests:'manage'}}
const text=n=>typeof n==='string'?n:Array.isArray(n)?n.map(text).join(''):n?.children?text(n.children):''
test('selection previews without saving; explicit save sends role identifier',async()=>{
 const writes=[];let tree
 await act(async()=>{tree=create(React.createElement(Page,{member,profiles,onSave:async(...args)=>{writes.push(args);return true}}))})
 assert.equal(writes.length,0)
 assert.match(text(tree.toJSON()),/Current access/)
 await act(async()=>tree.root.findByType('select').props.onChange({target:{value:'viewer'}}))
 assert.equal(writes.length,0)
 assert.match(text(tree.toJSON()),/Read-only event access/)
 await act(async()=>tree.root.findByType('button').props.onClick())
 assert.equal(writes[0][0].access_profile,'viewer')
 assert.equal(tree.root.findByType('select').props.value,'')
 await act(async()=>tree.unmount())
})
test('failed save retains preview and unavailable catalog never resets existing access',async()=>{
 let tree
 await act(async()=>{tree=create(React.createElement(Page,{member,profiles,onSave:async()=>false}))})
 await act(async()=>tree.root.findByType('select').props.onChange({target:{value:'viewer'}}))
 await act(async()=>tree.root.findByType('button').props.onClick())
 assert.equal(tree.root.findByType('select').props.value,'viewer')
 await act(async()=>tree.update(React.createElement(Page,{member,profiles:[],error:'Could not load'})))
 assert.equal(tree.root.findByType('select').props.disabled,true)
 assert.match(text(tree.toJSON()),/Guest list/)
 await act(async()=>tree.unmount())
})
