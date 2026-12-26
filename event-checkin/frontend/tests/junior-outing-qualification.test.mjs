import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import * as helpers from '../src/components/juniorOutingQualification.mjs'
const require=createRequire(import.meta.url),mod={exports:{}},timers=new Set()
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorOutingQualification.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:name=>name.endsWith('JuniorOutingPaymentReview')?{default:()=>null}:name.endsWith('.css')?{}:name.endsWith('.mjs')?helpers:require(name),setInterval:fn=>{timers.add(fn);return fn},clearInterval:fn=>timers.delete(fn),Date})
const Component=mod.exports.default,text=n=>typeof n==='string'?n:(n?.children||[]).map(text).join('')
test('paid search includes reviewed holds but authorization search only includes the approved roster',()=>{
 const paid={outing_qualification:{state:'paid_ready',paid:true,roster_authorized:false}}
 const held={outing_qualification:{state:'roster_hold',paid:true,roster_authorized:false}}
 const approved={outing_qualification:{state:'authorized',paid:true,roster_authorized:true}}
 const identity={outing_qualification:{state:'identity_review',paid:false,roster_authorized:false}}
 assert(helpers.matchesOutingFilter(paid,'paid'));assert(!helpers.matchesOutingFilter(paid,'authorized'))
 assert(helpers.matchesOutingFilter(held,'paid'));assert(helpers.matchesOutingFilter(held,'held'));assert(!helpers.matchesOutingFilter(held,'authorized'))
 assert(helpers.matchesOutingFilter(approved,'authorized'));assert(!helpers.matchesOutingFilter(identity,'paid'));assert(helpers.matchesOutingFilter(identity,'held'))
 assert(helpers.matchesOutingFilter({},'all'));assert(!helpers.matchesOutingFilter({},'paid'))
})
test('detail refresh changes qualification only and fails safely on unavailable status',async()=>{
 let next={state:'payment_pending',label:'Outing · payment pending',reason:'Payment is pending.',paid:false,roster_authorized:false},calls=[]
 const call=async(...args)=>{calls.push(args);if(next instanceof Error)throw next;return {qualification:next}}
 let tree;await act(async()=>{tree=create(React.createElement(Component,{qualification:{state:'authorized',label:'Outing authorized',reason:'Paid and approved.'},detail:true,childId:'child-1',call}))})
 assert.match(text(tree.toJSON()),/Outing authorized/)
 await act(async()=>{for(const tick of timers)await tick()})
 assert.match(text(tree.toJSON()),/payment pending/);assert.doesNotMatch(text(tree.toJSON()),/Outing authorized/)
 assert.deepEqual(calls,[['/children/child-1/outing-qualification']])
 next=new Error('Unavailable');await act(async()=>{for(const tick of timers)await tick()})
 assert.match(text(tree.toJSON()),/refresh needed/)
 await act(async()=>tree.unmount());assert.equal(timers.size,0)
})
test('other events without a connected source show no badge and make no refresh requests',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{detail:true,childId:'child-1',call:()=>{throw Error('Unexpected request')}}))})
 assert.equal(tree.toJSON(),null);assert.equal(timers.size,0);await act(async()=>tree.unmount())
})
