const digits=value=>String(value||'').replace(/\D/g,'')
export function phoneKey(value){let n=digits(value);if(n.startsWith('00'))n=n.slice(2);if(n.length===10&&!String(value||'').trim().startsWith('+'))n='1'+n;return n.length>=8&&n.length<=15?n:''}
export function phoneQuery(value){const term=String(value||'').trim();if(!/^[+\d\s().-]+$/.test(term))return '';let n=digits(term);if(n.startsWith('00'))n=n.slice(2);return n.length>=3?n:''}
export function matchesContact(person,query){
 const term=String(query||'').trim().toLowerCase()
 if(!term)return true
 if([person.name,person.email,person.phone,...(person.classrooms||[])].filter(Boolean).join(' ').toLowerCase().includes(term))return true
 const wanted=phoneQuery(term)
 return !!wanted&&digits(person.phone).includes(wanted)
}
