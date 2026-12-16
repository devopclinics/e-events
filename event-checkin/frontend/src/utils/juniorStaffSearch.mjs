import {phoneKey} from './contactSearch.mjs'
export {phoneKey,matchesContact as matchesStaff} from './contactSearch.mjs'
export function sharedStaffPhones(people=[]){
 const groups=new Map()
 for(const person of people){const key=phoneKey(person.phone);if(!key)continue;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(person)}
 return new Map([...groups].filter(([,people])=>people.length>1))
}
