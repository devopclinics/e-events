import {useEffect,useRef,useState} from 'react'
import {currentJuniorSession,soleJuniorSession} from '../utils/currentJuniorSession.mjs'

export function useCurrentJuniorSession(programme,today,groupKeys=[],preferred=''){
 const [session,setSession]=useState(()=>preferred||(soleJuniorSession(programme,today,groupKeys)||currentJuniorSession(programme,today,groupKeys)))
 const manual=useRef(!!preferred),day=useRef(today)
 const groupSignature=JSON.stringify([...new Set(groupKeys)].sort())
 useEffect(()=>{
  if(day.current!==today){day.current=today;manual.current=false}
  const update=()=>{if(!manual.current)setSession((soleJuniorSession(programme,today,JSON.parse(groupSignature))||currentJuniorSession(programme,today,JSON.parse(groupSignature))))}
  update()
  const timer=setInterval(update,30000)
  return()=>clearInterval(timer)
 },[programme,today,groupSignature])
 function choose(value){manual.current=true;setSession(value)}
 function reset(){manual.current=false;setSession((soleJuniorSession(programme,today,groupKeys)||currentJuniorSession(programme,today,groupKeys)))}
 return [session,choose,reset]
}
