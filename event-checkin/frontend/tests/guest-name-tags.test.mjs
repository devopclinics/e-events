import {build} from 'esbuild'
import {chromium,webkit,expect} from '@playwright/test'
import {mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import path from 'node:path'
import {createServer} from 'node:http'
import assert from 'node:assert/strict'
import {guestTagBrand,guestTagPeople,GUEST_TAG_LAYOUTS} from '../src/utils/guestNameTags.mjs'

assert.equal(GUEST_TAG_LAYOUTS.length,2)
assert.deepEqual(guestTagBrand({name:'Before You Say Yes, I Do · The Readiness Lab',event_date:'2027-01-02T15:00:00',timezone:'America/Chicago'}),{heading:'Readiness Lab',footer:'Before You Say Yes, I Do',date:'Jan 2, 2027'})
assert.equal(guestTagBrand({name:'Another Event',event_date:'invalid'}).date,'')
assert.equal(guestTagBrand({name:'A',event_date:'2027-01-02',timezone:'America/Chicago'}).date,'Jan 2, 2027')
assert.throws(()=>guestTagPeople({event:{id:'other'},guests:[],tables:[]},'event-one'),/could not be verified/)
const root=process.cwd(),dir=await mkdtemp(path.join(tmpdir(),'festio-guest-tags-'))
const fixture=`
import React from 'react';import{createRoot}from'react-dom/client';
import Tags from ${JSON.stringify(path.join(root,'src/components/GuestNameTags.jsx'))};
import{makeGuestNameTagPdf,renderGuestNameTag,guestTagPeople}from ${JSON.stringify(path.join(root,'src/utils/guestNameTags.mjs'))};
const event={id:'event-one',name:'Before You Say Yes, I Do · The Readiness Lab',event_date:'2027-01-02T15:00:00',timezone:'America/Chicago'};
const tables=[{id:'t-m',event_id:event.id,name:'M01',sort_order:0},{id:'t-f',event_id:event.id,name:'F01',sort_order:1},{id:'foreign',event_id:'event-two',name:'Other',sort_order:2}];
const guests=[
{id:'a',event_id:event.id,first_name:'Amina',last_name:'Yusuf',rsvp_status:'confirmed',table_id:'t-f'},
{id:'b',event_id:event.id,first_name:'Ahmad',last_name:'Ibrahim',rsvp_status:'confirmed',table_id:'t-m'},
{id:'c',event_id:event.id,first_name:'Declined',last_name:'Guest',rsvp_status:'declined',table_id:'t-f'},
{id:'d',event_id:event.id,first_name:'Unassigned',last_name:'Guest',rsvp_status:'confirmed',table_id:null},
{id:'e',event_id:event.id,first_name:'Invited',last_name:'Guest',rsvp_status:'invited',table_id:'t-m'},
{id:'f',event_id:event.id,first_name:'Test',last_name:'Guest',rsvp_status:'confirmed',table_id:'t-m',is_test:true},
{id:'g',event_id:event.id,first_name:'Foreign',last_name:'Table',rsvp_status:'confirmed',table_id:'foreign'}];
window.calls=[];window.mode='normal';
async function load(id){window.calls.push(id);if(window.mode==='error')throw Error('Read-only request failed');const result=structuredClone({event,guests,tables});if(window.mode==='moved'||(window.mode==='late'&&window.calls.length>=window.changeAt))result.guests[0].table_id='t-m';if(window.mode==='renamed')result.guests[0].last_name='Updated';if(window.mode==='cancelled')result.guests[0].rsvp_status='declined';return result;}
const root=createRoot(document.getElementById('root'));
window.mount=(ids,autoOpen=false)=>root.render(<Tags key={JSON.stringify(ids)+autoOpen} guestIds={ids} autoOpen={autoOpen} eventId={event.id} event={event} loadRoster={load}/>);
window.nested=()=>root.render(<dialog ref={node=>{if(node&&!node.open)node.showModal()}} onCancel={()=>window.parentCancelled=true}><Tags guestIds={['a']} eventId={event.id} event={event} loadRoster={load}/></dialog>);
window.pdf=async(options={})=>{const words=[],original=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(value,...args){words.push(value);return original.call(this,value,...args)};try{const people=guestTagPeople({event,guests,tables},event.id);const pdf=await makeGuestNameTagPdf(people,{event,...options});return{pages:pdf.getNumberOfPages(),width:pdf.internal.pageSize.getWidth(),height:pdf.internal.pageSize.getHeight(),words,data:pdf.output('datauristring')}}finally{CanvasRenderingContext2D.prototype.fillText=original}};
window.unicode=async()=>{const canvas=await renderGuestNameTag({name:'مريم عبد الرحمن',first_name:'مريم',last_name:'عبد الرحمن',table_code:'M01'},{event});return canvas.width>0};
window.longName=async()=>{const canvas=await renderGuestNameTag({name:'Abdullah Muhammad Ismail Abdurrahman Al-Husseini',first_name:'Abdullah Muhammad Ismail',last_name:'Abdurrahman Al-Husseini',table_code:'F11'},{event});return canvas.toDataURL()};
window.bad=async()=>{try{await makeGuestNameTagPdf([{name:'No assigned table'}],{event});return false}catch{return true}};
window.mount();
`
await build({jsx:'automatic',stdin:{contents:fixture,resolveDir:root,loader:'jsx'},bundle:true,outfile:path.join(dir,'app.js'),define:{'process.env.NODE_ENV':'"production"'}})
await writeFile(path.join(dir,'index.html'),'<html><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="app.css"><div id="root"></div><script src="app.js"></script></html>')
const server=createServer(async(req,res)=>{try{const file=req.url==='/'?'index.html':req.url.slice(1);res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(await readFile(path.join(dir,file)))}catch{res.statusCode=404;res.end()}}).listen(0,'127.0.0.1');await new Promise(resolve=>server.once('listening',resolve))
const artifacts=process.env.GUEST_TAG_ARTIFACT_DIR;if(artifacts)await mkdir(artifacts,{recursive:true})
let cases=0
try{for(const type of(process.env.GUEST_TAG_BROWSERS==='chromium'?[chromium]:[chromium,webkit])){
 const browser=await type.launch(type===webkit&&process.env.GUEST_TAG_WEBKIT_EXECUTABLE?{executablePath:process.env.GUEST_TAG_WEBKIT_EXECUTABLE}:{});try{for(const width of[390,1440]){
  const page=await browser.newPage({viewport:{width,height:950},acceptDownloads:true}),errors=[];page.on('pageerror',e=>errors.push(e.message))
  await page.goto('http://127.0.0.1:'+server.address().port);await page.getByRole('button',{name:'Print name tags',exact:true}).click();await expect(page.getByText('0 selected · 2 shown',{exact:true})).toBeVisible()
  assert.equal(await page.locator('.gnt-people input').count(),2);assert.equal(await page.locator('.gnt-people').getByText('Declined Guest').count(),0)
  await expect(page.getByAltText('Layout A name-tag preview with fictional details')).toBeVisible()
  for(const layout of['A','B'])for(const output of['brother','card']){
   const result=await page.evaluate(opts=>window.pdf(opts),{layout,output});assert.equal(result.pages,2);assert.ok(Math.abs(result.width-85.6)<.01);assert.ok(Math.abs(result.height-(output==='brother'?62:53.98))<.01)
   for(const text of['Amina','Yusuf','Ahmad','Ibrahim','M01','F01'])assert.ok(result.words.includes(text),text)
   assert.ok(!result.words.some(text=>/\b(TABLE|MEN|WOMEN|LEFT|RIGHT|SAMPLE)\b/.test(text)))
   if(artifacts&&width===1440&&type===chromium)await writeFile(path.join(artifacts,'sample-'+layout+'-'+output+'.pdf'),Buffer.from(result.data.split(',')[1],'base64'))
   cases++
  }
  assert.equal(await page.evaluate(()=>window.unicode()),true);assert.equal(await page.evaluate(()=>window.bad()),true);assert.ok((await page.evaluate(()=>window.longName())).startsWith('data:image/png'))
  await page.getByRole('radio',{name:'B · Table code first',exact:true}).check();await expect(page.getByAltText('Layout B name-tag preview with fictional details')).toBeVisible()
  await page.getByRole('combobox',{name:'Name tag table'}).selectOption('t-f');await expect(page.getByText('0 selected · 1 shown',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Select all shown',exact:true}).click()
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF',exact:true}).click();assert.equal((await download).suggestedFilename(),'Guest-name-tags-B-F01.pdf');assert.deepEqual(await page.evaluate(()=>window.calls),['event-one','event-one','event-one']);cases++
  for(const mode of['moved','renamed','cancelled']){
   await page.evaluate(value=>window.mode=value,mode);await page.getByRole('button',{name:'Download PDF',exact:true}).click();await expect(page.getByRole('alert')).toContainText('changed');await expect(page.getByRole('button',{name:'Download PDF',exact:true})).toBeDisabled();await page.evaluate(()=>window.mode='normal');await page.getByRole('button',{name:'Reload list',exact:true}).click();await expect(page.getByText('0 selected · 2 shown',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Select all shown',exact:true}).click();cases++
  }
  await page.evaluate(()=>{window.mode='late';window.changeAt=window.calls.length+2});await page.getByRole('button',{name:'Download PDF',exact:true}).click();await expect(page.getByRole('alert')).toContainText('changed');await expect(page.getByRole('button',{name:'Download PDF',exact:true})).toBeDisabled();await page.evaluate(()=>window.mode='normal');await page.getByRole('button',{name:'Reload list',exact:true}).click();await expect(page.getByText('0 selected · 2 shown',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Select all shown',exact:true}).click();cases++;
  await page.evaluate(()=>window.open=()=>null);const fallback=page.waitForEvent('download');await page.getByRole('button',{name:'Print',exact:true}).click();assert.ok((await fallback).suggestedFilename().endsWith('.pdf'));await expect(page.getByRole('alert')).toContainText('blocked');cases++
  await page.evaluate(()=>{window.printTab={opener:'old',document:{title:'',body:{textContent:''}},location:{href:''},close(){window.printClosed=true}};window.open=()=>window.printTab});await page.getByRole('button',{name:'Print',exact:true}).click();await page.waitForFunction(()=>window.printTab.location.href.startsWith('blob:'));assert.equal(await page.evaluate(()=>window.printTab.opener),null);cases++;
  await page.getByRole('button',{name:'Close name tags',exact:true}).click();await page.evaluate(()=>window.mount(['a'],true));await expect(page.getByRole('dialog',{name:'Guest name tags',exact:true})).toBeVisible();await expect(page.getByText('1 selected · 1 shown',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Close name tags',exact:true}).click();cases++
  await page.evaluate(()=>window.nested());await page.getByRole('button',{name:'Print name tag',exact:true}).click();await expect(page.locator('.gnt-dialog')).toBeVisible();await page.keyboard.press('Escape');await expect(page.locator('.gnt-dialog')).toHaveCount(0);assert.equal(await page.evaluate(()=>window.parentCancelled||false),false);await page.evaluate(()=>document.querySelector('dialog').close());cases++
  await page.evaluate(()=>window.mount(undefined,true));await expect(page.locator('.gnt-dialog')).toBeVisible();await page.evaluate(()=>window.mode='error');await page.getByRole('button',{name:'Reload list',exact:true}).click();await expect(page.getByRole('alert')).toContainText('Read-only request failed');await expect(page.getByRole('button',{name:'Download PDF',exact:true})).toBeDisabled();await page.evaluate(()=>window.mode='normal');await page.getByRole('button',{name:'Reload list',exact:true}).click();await expect(page.getByText('0 selected · 2 shown',{exact:true})).toBeVisible();cases++
  if(artifacts&&type===chromium)await page.screenshot({path:path.join(artifacts,'dialog-'+width+'.png'),fullPage:true})
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);await page.close()
 }}finally{await browser.close()}
}}finally{server.close();await rm(dir,{recursive:true,force:true})}
console.log(JSON.stringify({passed:true,cases,browsers:process.env.GUEST_TAG_BROWSERS==='chromium'?['chromium']:['chromium','webkit'],viewports:[390,1440]}))
