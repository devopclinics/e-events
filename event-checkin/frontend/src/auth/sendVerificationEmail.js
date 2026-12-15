export async function sendVerificationEmail(user,returnTo=''){
 if(!user)throw new Error('Sign in using your assigned email and password first.')
 const token=await user.getIdToken(true)
 const response=await fetch('/api/auth/verification-email',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({return_to:returnTo})})
 const result=await response.json().catch(()=>({}))
 if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Verification email could not be sent. Please try again.')
 return result
}
