import FestioLogo from '../components/branding/FestioLogo'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import PublicTicketCheckout from '../components/PublicTicketCheckout'
import { SpeakerCarousel } from '../components/SpeakerShowcase'
import { PartnerCarousel } from '../components/PartnerShowcase'
import { api } from '../api'
import './PublicTicketsPage.css'
import EventDiscovery from './EventDiscovery'

const tone={panelStrong:'#ffffff',border:'#d8e1df',text:'#102c2a',muted:'#657674',accent:'#d89b45'}
const date=(value,options={})=>value?new Intl.DateTimeFormat(undefined,{month:'long',day:'numeric',year:'numeric',...options}).format(new Date(value)):''

export default function PublicTicketsPage({embed=false}) {
  const {eventId}=useParams()
  const [events,setEvents]=useState(null)
  const [loadError,setLoadError]=useState('')
  const [retry,setRetry]=useState(0)
  const [speakers,setSpeakers]=useState(null)
  const [partners,setPartners]=useState(null)
  useEffect(()=>{
    let cancelled=false; setEvents(null); setLoadError('')
    const read=async url=>{const r=await fetch(url,{cache:'no-store'});if(r.status===404&&eventId)return null;if(!r.ok)throw new Error('Event information could not be loaded. Please try again.');return r.json()}
    const request=eventId?read(`/api/ticketing/public/events/${encodeURIComponent(eventId)}`).then(d=>d?[d]:[]):Promise.allSettled([read('/api/ticketing/public/events'),read('/api/discovery/events')]).then(results=>{
      if(results.every(r=>r.status==='rejected'))throw results[0].reason
      const rows=new Map()
      for(const r of results)if(r.status==='fulfilled')for(const e of r.value?.events||[])rows.set(e.id,e)
      return [...rows.values()]
    })
    request.then(rows=>{if(!cancelled)setEvents(rows)})
      .catch(e=>{if(!cancelled){setEvents([]);setLoadError(e.message)}})
    return()=>{cancelled=true}
  },[eventId,retry])
  const event=eventId ? events?.find(item=>item.id===eventId) : null
  // Speaker/Partner Showcase cross-link — same public token endpoints the
  // standalone pages and FestioHub's Speakers tab use, not a separate copy.
  useEffect(()=>{
    if(event?.speaker_enabled&&event?.speaker_token) api.getSpeakerPage(event.speaker_token).then(d=>setSpeakers(d.speakers)).catch(()=>setSpeakers(null))
    else setSpeakers(null)
  },[event?.speaker_token])
  useEffect(()=>{
    if(event?.partner_enabled&&event?.partner_token) api.getPartnerPage(event.partner_token).then(d=>setPartners(d.partners)).catch(()=>setPartners(null))
    else setPartners(null)
  },[event?.partner_token])
  useEffect(()=>{
    if(!event)return
    document.title=`${event.name} Tickets | Festio`
    const script=document.createElement('script'); script.type='application/ld+json'
    script.text=JSON.stringify({'@context':'https://schema.org','@type':'Event',name:event.name,description:event.description||undefined,startDate:event.event_date,endDate:event.event_end_date||undefined,image:event.cover_image?[event.cover_image]:undefined,location:{'@type':'Place',name:event.venue_name||undefined,address:event.venue_address||undefined},offers:{'@type':'Offer',url:event.sales_url,price:Number(event.from_price||0)/100,priceCurrency:event.currency,availability:'https://schema.org/InStock'}})
    document.head.appendChild(script); return()=>{script.remove();document.title='Festio'}
  },[event])
  if(eventId) return <main className={`pt-store ${embed?'embed':''}`}>
    {!embed&&<nav><a href="/" className="pt-brand"><FestioLogo size={34} /></a><a href="/tickets">Find events</a></nav>}
    {!embed&&(events===null?<div className="pt-loading">Loading event...</div>:event?<header className="pt-event-hero" style={event.cover_image?{backgroundImage:`linear-gradient(90deg,rgba(6,20,19,.92),rgba(6,20,19,.35)),url("${event.cover_image}")`}:{}}><div><span className="pt-live">{event.timing==='current'?'Happening now':'Upcoming event'}</span><h1>{event.name}</h1><p className="pt-description">{event.description||'Join us for an unforgettable experience.'}</p><div className="pt-facts"><span><b>{date(event.event_date,{weekday:'long',timeZone:event.timezone || 'UTC'})}</b>{event.event_end_date&&event.event_end_date!==event.event_date?` to ${date(event.event_end_date,{timeZone:event.timezone || 'UTC'})}`:''}</span><span><b>{event.venue_name||'Venue'}</b>{event.venue_address||'Details provided by the organizer'}</span><span><b>Official tickets</b>Secure checkout and unique QR admission</span></div><a href="#tickets" className="pt-primary">Choose tickets</a></div></header>:<div className="pt-not-found"><h1>{loadError ? "Unable to load event" : "Event tickets unavailable"}</h1><p>{loadError || "Ticket sales are not currently available for this event."}</p>{loadError && <button onClick={()=>setRetry(n=>n+1)}>Try again</button>}<a href="/tickets">Browse events</a></div>)}
    {!embed&&event&&(speakers?.length>0||partners?.length>0)&&<div style={{maxWidth:1080,margin:'0 auto',padding:'0 20px 8px'}}>
      {speakers?.length>0&&<section style={{marginBottom:28}}>
        <h2 style={{fontSize:15,fontWeight:800,margin:'0 0 12px',color:tone.text}}>Meet our speakers</h2>
        <SpeakerCarousel speakers={speakers}/>
      </section>}
      {partners?.length>0&&<section style={{marginBottom:8}}>
        <h2 style={{fontSize:15,fontWeight:800,margin:'0 0 12px',color:tone.text}}>Meet our partners</h2>
        <PartnerCarousel partners={partners}/>
      </section>}
    </div>}
    {event && <div className="pt-checkout"><PublicTicketCheckout eventId={eventId} tone={tone}/></div>}{embed && !event && <p role="status">{events===null ? "Loading event…" : loadError || "Ticket sales are unavailable."}</p>}
    {!embed&&event&&<footer className="pt-footer"><span>Powered by <FestioLogo size={23} inverse /></span><span>Secure checkout · Unique QR tickets · Mobile entry</span></footer>}
  </main>
  return <EventDiscovery events={events} loadError={loadError} onRetry={() => setRetry(n => n + 1)} />
}
