import {api} from '../api'

// The server applies the existing guest-export permission and returns only
// name/table/seat fields. QR images use the existing guest-pass image endpoint;
// contacts, raw pass tokens and guest notes are never requested.
export async function loadGuestNameTagRoster(eventId){
 return api.guestNameTagRoster(eventId)
}
