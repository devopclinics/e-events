import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import {createRequire} from 'node:module'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),module={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorStaffOnboarding.jsx',import.meta.url),'utf8'),{loader:'jsx',format:'cjs',jsx:'automatic'}).code,{module,exports:module.exports,encodeURIComponent,window:{print(){}},document:{getElementById:()=>null},require:n=>n==='react-router-dom'?{Link:'Link'}:n.endsWith('.css')?{}:req(n)})
const text=n=>typeof n==='string'?n:Array.isArray(n)?n.map(text).join(''):n?.children?text(n.children):''
test('public staff onboarding preserves all seven steps and event-specific account links across three stages',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(module.exports.default,{eventId:'event-id'}))})
 const links=tree.root.findAllByType('Link').map(n=>n.props.to)
 for(const page of ['register','login'])assert.ok(links.includes('/'+page+'?next='+encodeURIComponent('/juniors/?event=event-id&tab=welcome')))
 assert.equal(tree.root.findAllByType('li').length,7)
 const visible=()=>tree.root.findAllByType('li').filter(n=>!n.props.hidden)
 assert.equal(visible().length,3)
 for(const [stage,count] of [['Start with confidence',2],['Care, then hand over',2],['Get connected',3]]){
  const button=tree.root.findAllByType('button').find(n=>n.props['aria-pressed']!==undefined&&text(n.children).includes(stage));await act(async()=>button.props.onClick());assert.equal(visible().length,count)
 }
 const content=text(tree.toJSON());for(const word of ['exact address','verify','authorized','handover','physically','Never leave'])assert.ok(content.includes(word),word)
 await act(async()=>tree.unmount())
})
test('signed-in staff can open own shifts and the full guide without signup links',async()=>{
 const calls=[];let tree;await act(async()=>{tree=create(React.createElement(module.exports.default,{eventId:'event',signedIn:true,onNavigate:tab=>calls.push(tab)}))})
 assert.equal(tree.root.findAllByType('Link').length,0)
 for(const label of ['Open my shifts','Open the complete visual guide']){
  const button=tree.root.findAllByType('button').find(n=>text(n.children).includes(label));await act(async()=>button.props.onClick())
 }
 assert.deepEqual(calls,['volunteers','guide']);await act(async()=>tree.unmount())
})
