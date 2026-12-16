import test from 'node:test'
import assert from 'node:assert/strict'
import {matchesStaff,phoneKey,sharedStaffPhones} from '../src/utils/juniorStaffSearch.mjs'
const person={name:'Example Teacher',email:'teacher@example.com',phone:'+18327941707',classrooms:['Group A']}
test('phone search handles common formatting, country codes and partial numbers',()=>{
 for(const query of ['8327941707','(832) 794-1707','832-794-1707','+1 (832) 794-1707','0018327941707','794-1707',' 832 794 '])assert.equal(matchesStaff(person,query),true,query)
 assert.equal(matchesStaff(person,'999-1234'),false)
 assert.equal(matchesStaff(person,'teacher832'),false)
 for(const query of ['Teacher','TEACHER@EXAMPLE','Group A',''])assert.equal(matchesStaff(person,query),true,query)
})
test('shared phones use normalized full numbers, not similar names or suffixes',()=>{
 const rows=[person,{name:'Other person',phone:'(832) 794-1707'},{name:'Same suffix, different country',phone:'+2348327941707'},{name:'No phone'},{name:'Incomplete',phone:'1707'}]
 const groups=sharedStaffPhones(rows)
 assert.equal(groups.size,1)
 assert.equal(groups.get(phoneKey(person.phone)).length,2)
 assert.equal(rows.length,5)
 assert.equal(phoneKey('+2347040234158'),'2347040234158')
 assert.equal(matchesStaff({phone:'+2347040234158'},'+234 704 023 4158'),true)
})
