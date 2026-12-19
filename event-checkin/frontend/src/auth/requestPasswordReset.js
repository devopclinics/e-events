export async function requestPasswordReset(email){
 const response=await fetch('/api/auth/password-reset',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:email.trim()})})
 const result=await response.json().catch(()=>({}))
 if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Password reset could not be requested. Please try again.')
 return result
}
