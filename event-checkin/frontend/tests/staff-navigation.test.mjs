import test from 'node:test'
import assert from 'node:assert/strict'
import {canSeeStaffNavigation,staffRouteFeature} from '../src/lib/staffFeatures.js'
const user={role:'official'}, gate=({user})=>user.role==='admin'
const website={id:'website',to:'/design-studio-redesign/website',gate}
test('website grant is independent of design',()=>{
 assert.equal(staffRouteFeature(website.to),'website')
 for(const level of ['view','manage']) assert.equal(canSeeStaffNavigation(website,{user,event:{my_feature_permissions:{website:level}}}),true)
 assert.equal(canSeeStaffNavigation({id:'design',to:'/design-studio-redesign',gate},{user,event:{my_feature_permissions:{website:'manage'}}}),false)
 assert.equal(canSeeStaffNavigation({id:'design',to:'/design-studio-redesign',gate},{user,event:{my_feature_permissions:{design:'view'}}}),true)
})
test('event permissions never grant organization or platform access',()=>{
 for(const [id,to] of [['org','/billing-redesign'],['console','/superadmin-redesign'],['media','/media-redesign']]) assert.equal(canSeeStaffNavigation({id,to,gate},{user,event:{my_feature_permissions:{settings:'manage',overview:'manage'}}}),false)
})
test('non-role gates and legacy visibility remain enforced',()=>{
 const link={id:'ticketing',to:'/ticketing-redesign',gate:({user,ticketingMaster})=>user.role==='admin'&&ticketingMaster}
 const event={my_feature_permissions:{ticketing:'manage'}}
 assert.equal(canSeeStaffNavigation(link,{user,event,ticketingMaster:false}),false)
 assert.equal(canSeeStaffNavigation(link,{user,event,ticketingMaster:true}),true)
 assert.equal(canSeeStaffNavigation(website,{user,event:{my_feature_permissions:{}}}),false)
 assert.equal(canSeeStaffNavigation(website,{user:{role:'admin'},event:{}}),true)
 assert.equal(canSeeStaffNavigation(website,{user,event:{}}),false)
})

test('redesign suffix does not imply Design Studio access',()=>{ for(const [path,feature] of [['/admin-redesign','overview'],['/ticketing-redesign','ticketing'],['/billing-redesign','settings'],['/design-studio-redesign','design']]) assert.equal(staffRouteFeature(path),feature) })

test('setup guide follows event manager assignment rather than global account role',()=>{
 const guide={id:'guide',to:'/setup-redesign?view=guide',gate:({user})=>['admin','event_manager'].includes(user.role)}
 assert.equal(canSeeStaffNavigation(guide,{user,event:{my_access_role:'event_manager',my_feature_permissions:{settings:'manage'}}}),true)
 assert.equal(canSeeStaffNavigation(guide,{user,event:{my_access_role:'official',my_feature_permissions:{settings:'manage'}}}),false)
})
