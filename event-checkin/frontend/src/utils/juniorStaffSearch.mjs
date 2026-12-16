const digits=value=>String(value||'').replace(/\D/g,'')
export function phoneKey(value){let n=digits(value);if(n.startsWith('00'))n=n.slice(2);if(n.length===10&&!String(value||'').trim().startsWith('+'))n='1'+n;return n.length>=8&&n.length<=15?n:''}
export function matchesStaff(person,query){
 const term=String(query||'').trim().toLowerCase()
 if(!term)return true
 if([person.name,person.email,person.phone,...(person.classrooms||[])].filter(Boolean).join(' ').toLowerCase().includes(term))return true
 if(!/^[+\d\s().-]+$/.test(term))return false
 let wanted=digits(term);if(wanted.startsWith('00'))wanted=wanted.slice(2)
 return wanted.length>=3&&digits(person.phone).includes(wanted)
}
export function sharedStaffPhones(people=[]){
 const groups=new Map()
 for(const person of people){const key=phoneKey(person.phone);if(!key)continue;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(person)}
 return new Map([...groups].filter(([,people])=>people.length>1))
}
