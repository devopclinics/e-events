import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorPickupCollector.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:req})
const Component=mod.exports.default,parent={id:'p',name:'Saved Parent',relationship:'parent',phone:'+12025550146',email:'parent@example.com',adult_verified:true,pickup_authorized:true}
async function render(extra={}){let tree;const props={collectors:[parent],canAdd:true,isNew:false,onNewChange(){},childId:'child',...extra};await act(async()=>{tree=create(React.createElement(Component,props))});return{tree,props}}
const select=t=>t.root.findByProps({'aria-label':'Authorized collector'})
const input=(t,name)=>t.root.findAllByType('input').find(n=>n.props.name===name)
const text=n=>n.children.map(x=>typeof x==='string'?x:text(x)).join('')
test('A single saved authorized guardian defaults with name and phone; identity remains unchecked',async()=>{const{tree}=await render();assert.equal(select(tree).props.value,'p');assert.match(text(tree.root),/Saved Parent/);assert.match(text(tree.root),/\+12025550146/);assert.equal(input(tree,'identity_checked').props.checked,false);assert.equal(input(tree,'collector_name'),undefined);assert.equal(input(tree,'verify_existing_collector'),undefined);await act(async()=>tree.unmount())})
test('Saved unverified guardian fills automatically without editable name or phone and needs explicit checks',async()=>{const{tree}=await render({collectors:[{...parent,adult_verified:false,pickup_authorized:false}]});assert.equal(select(tree).props.value,'p');assert.equal(input(tree,'verify_existing_collector').props.value,'yes');for(const name of ['collector_adult_verified','collector_authorization_confirmed','identity_checked']){assert.equal(input(tree,name).props.checked,false);assert.equal(input(tree,name).props.required,true)}assert.equal(input(tree,'collector_name'),undefined);assert.equal(input(tree,'collector_phone'),undefined);await act(async()=>tree.unmount())})
test('Several verified parents require selection and collector changes clear identity verification',async()=>{const second={...parent,id:'p2',name:'Other parent'};const{tree}=await render({collectors:[parent,second]});assert.equal(select(tree).props.value,'');await act(async()=>select(tree).props.onChange({target:{value:'p',setCustomValidity(){}}}));await act(async()=>input(tree,'identity_checked').props.onChange({target:{checked:true,setCustomValidity(){}}}));assert.equal(input(tree,'identity_checked').props.checked,true);await act(async()=>select(tree).props.onChange({target:{value:'p2',setCustomValidity(){}}}));assert.equal(input(tree,'identity_checked').props.checked,false);await act(async()=>tree.unmount())})
test('Users without contact-edit permission cannot select an unverified contact',async()=>{const{tree}=await render({canAdd:false,collectors:[{...parent,adult_verified:false,pickup_authorized:false}]});assert.equal(select(tree).props.value,'');assert.equal(select(tree).props.disabled,true);assert.equal(input(tree,'verify_existing_collector'),undefined);await act(async()=>tree.unmount())})
test('Changed saved details invalidate the in-person identity check',async()=>{const{tree,props}=await render();await act(async()=>input(tree,'identity_checked').props.onChange({target:{checked:true,setCustomValidity(){}}}));await act(async()=>tree.update(React.createElement(Component,{...props,collectors:[{...parent,phone:'+12025550147'}]})));assert.equal(input(tree,'identity_checked').props.checked,false);await act(async()=>tree.unmount())})
