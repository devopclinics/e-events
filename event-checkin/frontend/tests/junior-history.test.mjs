import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorHistoryList.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:n=>n==='react'?React:req(n)})
const Component=mod.exports.default
const row=(id,created_at='2020-01-01T00:00:00')=>({id,created_at,status:'paused'})
const content=rows=>React.createElement('ol',null,rows.map(r=>React.createElement('li',{key:r.id},r.id+':'+r.status)))
const props={items:[row('new')],initialCursor:'new',path:'/notifications/history',buttonLabel:'Load older notifications',renderItems:content}
const button=tree=>tree.root.findAllByType('button')[0]
async function render(extra){let tree;await act(async()=>{tree=create(React.createElement(Component,{...props,...extra}))});return tree}

test('Older rows remain visible after live first-page refresh, without duplicates',async()=>{
 const calls=[],call=async p=>{calls.push(p);return{items:[row('old')],next_cursor:null}}
 const tree=await render({call});await act(async()=>button(tree).props.onClick())
 assert.equal(tree.root.findAllByType('li').length,2);assert.equal(tree.root.findAllByType('button').length,0)
 await act(async()=>tree.update(React.createElement(Component,{...props,call,items:[row('newer','2021-01-01T00:00:00'),{...row('new'),status:'delivered'}]})))
 const text=tree.root.findAllByType('li').map(li=>li.children.join(''))
 assert.deepEqual(text.sort(),['new:delivered','newer:paused','old:paused']);assert.match(calls[0],/before_id=new&limit=100$/)
 await act(async()=>tree.unmount())
})
test('Failed older-page requests retain the cursor and can be retried',async()=>{
 let attempts=0;const tree=await render({call:async()=>{if(++attempts===1)throw Error('Reconnect and retry');return{items:[row('old')],next_cursor:null}}})
 await act(async()=>button(tree).props.onClick());assert.equal(tree.root.findByProps({role:'alert'}).children.join(''),'Reconnect and retry')
 await act(async()=>button(tree).props.onClick());assert.equal(attempts,2);assert.equal(tree.root.findAllByProps({role:'alert'}).length,0);assert.equal(tree.root.findAllByType('li').length,2)
 await act(async()=>tree.unmount())
})
test('A different keyed child starts with only its own history',async()=>{
 const call=async()=>({items:[row('private-old')],next_cursor:null});const tree=await render({call})
 await act(async()=>button(tree).props.onClick())
 await act(async()=>tree.update(React.createElement(Component,{...props,key:'other-child',call,items:[row('other')],initialCursor:null})))
 assert.deepEqual(tree.root.findAllByType('li').map(li=>li.children.join('')),['other:paused'])
 await act(async()=>tree.unmount())
})
test('History without another page does not expose a load control',async()=>{
 const tree=await render({initialCursor:null,call:()=>assert.fail('No history request expected')})
 assert.equal(tree.root.findAllByType('button').length,0);await act(async()=>tree.unmount())
})
