export function fillMessage(text, values) {
 return text.replace(/{{\s*(\w+)\s*}}/g,(token,key)=>values[key]||token)
}
