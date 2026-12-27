import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {currentJuniorSession,soleJuniorSession} from '../src/utils/currentJuniorSession.mjs'
import {useCurrentJuniorSession} from '../src/hooks/useCurrentJuniorSession.js'
const today='2026-12-25',now=Date.parse('2026-12-25T10:00:00-05:00')
const session={id:'daytime',date:today,starts_at:'2026-12-25T08:00:00-05:00',ends_at:'2026-12-25T19:30:00-05:00',groups:['A','B']}
const programme={session_recording_available:true,sessions:[session]}
test('Defaults to the current event-local custody session for the child or siblings',()=>{assert.equal(currentJuniorSession(programme,today,['A'],now),'daytime');assert.equal(currentJuniorSession(programme,today,['A','B'],now),'daytime')})
test('Start is inclusive and end exclusive across timezone offsets',()=>{assert.equal(currentJuniorSession(programme,today,[],Date.parse('2026-12-25T13:00:00Z')),'daytime');assert.equal(currentJuniorSession(programme,today,[],Date.parse(session.ends_at)),'');assert.equal(currentJuniorSession(programme,today,[],Date.parse(session.starts_at)-1),'')})
test('Unavailable, other-day, wrong-group and malformed sessions do not default',()=>{assert.equal(currentJuniorSession({...programme,session_recording_available:false},today,[],now),'');assert.equal(currentJuniorSession(programme,'2026-12-26',[],now),'');assert.equal(currentJuniorSession(programme,today,['C'],now),'');assert.equal(currentJuniorSession({...programme,sessions:[{...session,starts_at:null}]},today,[],now),'')})
test('Overlapping compatible sessions require a choice; groups can disambiguate',()=>{const p={...programme,sessions:[session,{...session,id:'other',groups:['B']}]};assert.equal(currentJuniorSession(p,today,[],now),'');assert.equal(currentJuniorSession(p,today,['A'],now),'daytime')})
test('Async programme data fills the default while manual choices remain selected',async()=>{
 const original=Date.now;Date.now=()=>now;let value,tree
 function Probe({data=programme,preferred=''}){value=useCurrentJuniorSession(data,today,['A'],preferred);return null}
 try{
  await act(async()=>{tree=create(React.createElement(Probe,{data:null}))});assert.equal(value[0],'')
  await act(async()=>tree.update(React.createElement(Probe,{})));assert.equal(value[0],'daytime')
  await act(async()=>value[1]('manual'));await act(async()=>tree.update(React.createElement(Probe,{data:{...programme}})));assert.equal(value[0],'manual')
  await act(async()=>value[2]());assert.equal(value[0],'daytime')
 }finally{if(tree)await act(async()=>tree.unmount());Date.now=original}
})
test('Explicit entry stays selected and automatic defaults follow session boundaries',async()=>{
 const original=Date.now,interval=global.setInterval,clear=global.clearInterval;let clock=now,tick,value,tree
 Date.now=()=>clock;global.setInterval=fn=>{tick=fn;return 1};global.clearInterval=()=>{}
 const data={...programme,sessions:[session,{...session,id:'gala',starts_at:session.ends_at,ends_at:'2026-12-25T23:00:00-05:00'}]}
 function Probe({preferred=''}){value=useCurrentJuniorSession(data,today,['A'],preferred);return null}
 try{
  await act(async()=>{tree=create(React.createElement(Probe,{preferred:'explicit'}))});assert.equal(value[0],'explicit');await act(async()=>tick());assert.equal(value[0],'explicit')
  await act(async()=>value[2]());assert.equal(value[0],'daytime');clock=Date.parse(session.ends_at);await act(async()=>tick());assert.equal(value[0],'gala')
  clock=Date.parse('2026-12-25T23:00:00-05:00');await act(async()=>tick());assert.equal(value[0],'')
 }finally{if(tree)await act(async()=>tree.unmount());Date.now=original;global.setInterval=interval;global.clearInterval=clear}
})

test('A single published session is selected only for its day and compatible groups',()=>{
 assert.equal(soleJuniorSession(programme,today,['A','B']),'daytime')
 assert.equal(soleJuniorSession(programme,'2026-12-27',['A']),'')
 assert.equal(soleJuniorSession(programme,today,['C']),'')
 assert.equal(soleJuniorSession({...programme,session_recording_available:false},today,[]),'')
 assert.equal(soleJuniorSession({...programme,sessions:[session,{...session,id:'gala'}]},today,[]),'')
})
