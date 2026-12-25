import {juniorActionCan,juniorCan} from './juniorPermissions.js'

export const QUICK_STATIONS=[['arrival','Arrival / daily drop-off'],['classroom','Support / classroom receipt'],['movements','Departures / returns'],['pickup','Authorized pickup']]

// A presentation choice only. Every write still uses the existing action endpoint.
export function quickActions(child,station,config={}) {
 if(!child||child.prior_day_unresolved)return []
 const here=['reception','support_desk','classroom'].includes(child.location)
 let actions=[]
 if(station==='arrival'&&['not_arrived','released'].includes(child.location)) {
  if(child.location==='released'&&child.started_today)return [] // Re-entry needs deliberate review in the standard record.
  if(config.dropoff_start_date&&!child.convention_admitted)actions=['convention_checkin']
  else if(!config.dropoff_start_date||child.today>=config.dropoff_start_date)actions=['dropoff']
 }
 if(station==='classroom'&&['reception','support_desk'].includes(child.location)) {
  if(child.allergy===null||child.accommodation===null)actions=['screening']
  else if(!child.screening_wristband_assigned)actions=['assign_wristband']
  else {
   const desks=[...(child.allergy&&!child.allergy_cleared?['clear_allergy']:[]),...(child.accommodation&&!child.accommodation_cleared?['clear_accommodation']:[])]
   actions=desks.length?desks:['classroom']
  }
 }
 if(station==='movements') {
  if(['clinic','other'].includes(child.location))actions=['return']
  else if(child.location==='outing')actions=['outing_return']
  else if(here)actions=['clinic','other',...(child.location==='classroom'?['outing_depart']:[])]
 }
 if(station==='pickup'&&here)actions=['release']
 return actions.filter(action=>juniorActionCan(config,action))
}

export function quickStationAvailable(station,config){return station==='arrival'?juniorCan(config,'dropoff'):station==='classroom'?juniorCan(config,'movements')||juniorCan(config,'support')||juniorCan(config,'dropoff'):station==='pickup'?juniorCan(config,'pickup'):juniorCan(config,'movements')}

export function quickWaiting(child,station,config={}) {
 if(child.prior_day_unresolved)return 'Previous-day custody is still open. A supervisor must reconcile it in the standard record.'
 if(child.location==='released'&&child.started_today)return 'Pickup is complete for today. Use the standard record for a deliberate same-day re-entry.'
 if(station==='arrival')return child.started_today?'Today’s JP drop-off is already recorded. Continue with the classroom or movement station.':config.dropoff_start_date&&child.today<config.dropoff_start_date?'Platform arrival is complete. JP drop-off begins '+config.dropoff_start_date+'.':'This child is already in JP custody. Use their current station.'
 if(station==='pickup'&&['clinic','other','outing'].includes(child.location))return 'The child is still recorded away. Confirm the actual return at the movement station before pickup.'
 if(station==='classroom'&&child.location==='classroom')return 'Classroom arrival is already recorded.'
 if(station==='classroom'&&['reception','support_desk'].includes(child.location))return 'An authorized support volunteer must complete the outstanding screening or wristband review.'
 return 'No action is available at this station for the child’s current location and your permissions. Use the standard record or ask your supervisor.'
}

export function defaultQuickStation(config){return quickStationAvailable('classroom',config)?'classroom':QUICK_STATIONS.find(([key])=>quickStationAvailable(key,config))?.[0]||'arrival'}
