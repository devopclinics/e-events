import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const require=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorMovementHistory.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require})
const Component=mod.exports.default,text=n=>typeof n==='string'?n:(n?.children||[]).map(text).join('')
test('import metadata and incomplete correction entries render without crashing or exposing source notes',async()=>{
 const rows=[{id:'import',action:'correction',correction:{source:'Full JP participant list',participant_id:'TEST-001',allergy_source:'PRIVATE'}},{id:'new-import',action:'correction',record_source:'roster_import',correction:null},{id:'partial',action:'correction',correction:{after:{name:'Updated name'}}},{id:'bad',action:'correction',correction:'invalid'},{id:'reason',action:'correction',correction:{before:{},after:{},reason:{private:'PRIVATE'}}}].map(m=>({...m,occurred_at:'2026-12-06T20:00:00',from_location:'not_arrived',to_location:'not_arrived'}))
 let tree;await act(async()=>{tree=create(React.createElement(Component,{rows,childName:'Test child'}))})
 assert.equal(tree.root.findAllByType('li').length,5)
 assert.match(text(tree.toJSON()),/Registration details imported/);assert.doesNotMatch(text(tree.toJSON()),/PRIVATE/)
 await act(async()=>tree.unmount())
})
test('real name corrections and Platform check-in history remain visible',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Component,{ncnmo:true,childName:'New name',rows:[{id:'edit',action:'correction',occurred_at:'2026-12-06T20:00:00Z',correction:{before:{name:'Old name'},after:{name:'New name'},reason:'Correct spelling'}},{id:'check',action:'convention_checkin',occurred_at:'2026-12-06T20:00:00Z'}]}))})
 assert.match(text(tree.toJSON()),/Old name → New name · Correct spelling/);assert.match(text(tree.toJSON()),/Platform check-in/)
 await act(async()=>tree.unmount())
})
