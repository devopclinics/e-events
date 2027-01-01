import {dateTimeToISO} from '../components/live/simpleWorkspace.mjs'
export const programmeDisplayRequest = sourceStepId => ({source_step_id:sourceStepId||null})
export function programmeEditPayload(edit, zone) {
  return {expected_revision:edit.revision,title:edit.title,starts_at:dateTimeToISO(edit.start,zone),ends_at:dateTimeToISO(edit.end,zone),speaker:edit.speaker||'',description:edit.description||''}
}
