import {Link,useNavigate} from 'react-router-dom'
import GuestNameTags from '../components/GuestNameTags'
import {loadGuestNameTagRoster} from '../lib/guestNameTagRoster'
import {useEventDetails} from '../hooks/useEventDetails'
import {useCurrentEvent} from '../hooks/useCurrentEvent'

export default function GuestNameTagsPage(){
 const navigate=useNavigate()
 const [eventId,setCurrentEvent]=useCurrentEvent()
 const {event,loading,error,refresh}=useEventDetails(eventId)
 const activeEvent=event?.id===eventId?event:null
 return <main className="gnt-page"><Link to="/events-redesign">← Events</Link><h1>Print guest name tags</h1><p>{activeEvent?.name||'Choose your guests and print their assigned table codes.'}</p>{error&&<p role="alert">{error} <button type="button" onClick={refresh}>Retry</button></p>}{loading&&<p role="status">Loading event…</p>}{!loading&&!error&&!activeEvent&&<p role="alert">This event is unavailable. Check your permissions or event selection.</p>}{activeEvent&&<><p>Use your saved assignments to print individual guests, one table or all confirmed guests. Download a PDF for the print station or open the print dialog.</p><div className="gnt-page-actions"><GuestNameTags key={eventId} eventId={eventId} event={activeEvent} loadRoster={loadGuestNameTagRoster} autoOpen/><button type="button" className="rr-btn secondary" onClick={()=>{if(setCurrentEvent(eventId)!==false)navigate('/guests-redesign')}}>Open guest list</button></div><p>Choose the red-and-black design or either original black-only layout. Tags use saved table assignments and available seat numbers.</p></>}</main>
}
