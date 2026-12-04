// Only an event workspace sign-in requests the one-time staff welcome.
export function juniorSigninMeUrl(returnTo='',page={pathname:'',search:''}){
 const plain='/api/auth/me',origin='https://festio.events'
 try{
  let target=returnTo
  if(!target&&['/login','/login/'].includes(page.pathname))target=new URLSearchParams(page.search||'').get('next')||''
  if(!target)target=(page.pathname||'')+(page.search||'')
  const url=new URL(target,origin)
  if(url.origin!==origin||!['/juniors','/juniors/','/junior-platform','/junior-platform/'].includes(url.pathname))return plain
  const event=url.searchParams.get('event')
  return event?plain+'?junior_event_id='+encodeURIComponent(event):plain
 }catch{return plain}
}
