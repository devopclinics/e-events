import {api} from '../api'

export async function loadGuestNameTagRoster(eventId){
 const [events,guests,tables]=await Promise.all([api.listEvents(),api.listGuests(eventId),api.listTables(eventId)])
 const event=events.find(item=>item.id===eventId)
 if(!event)throw new Error('This event is unavailable. Check your event selection and permissions.')
 return {event,guests,tables}
}
