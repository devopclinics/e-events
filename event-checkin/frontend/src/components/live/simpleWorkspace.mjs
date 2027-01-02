import { ACTIVITY_DISPLAY_SCENES } from './displayScenes.mjs'
export const LIVE_PHASES = { before: 'Before the event', during: 'During the event', after: 'After the event' }
export const SIMPLE_TYPES = { single: 'Single choice', multiple: 'Multiple choice', rating: 'Rating', text: 'Open text', word: 'Word cloud', qna: 'Q&A', quiz: 'Quiz' }
export const hasChoices = kind => ['single', 'multiple', 'quiz'].includes(kind)
export const textKind = kind => ['text', 'word', 'qna'].includes(kind)
const parts = (date, zone) => Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: zone, year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23' }).formatToParts(new Date(date)).filter(x=>x.type!=='literal').map(x=>[x.type,x.value]))
export function localDateTime(iso, zone) {
  if(!iso) return ''
  const p=parts(iso,zone)
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`
}
export function dateTimeToISO(value, zone) {
  if(!value) return null
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) throw new Error('Choose a valid opening and closing time.')
  const wall=Date.parse(value+'Z'), offsets=new Set()
  for(const hours of [-24,0,24]) {
    const probe=wall+hours*3600000,p=parts(probe,zone)
    offsets.add(Date.UTC(+p.year,+p.month-1,+p.day,+p.hour,+p.minute,+p.second)-probe)
  }
  const candidates=[...offsets].map(offset=>new Date(wall-offset).toISOString()).filter(iso=>localDateTime(iso,zone)===value)
  if(candidates.length!==1) throw new Error(candidates.length?'This time occurs twice when daylight saving changes. Choose another time.':'This time does not exist when daylight saving changes. Choose another time.')
  return candidates[0]
}
export function blankDraft(phase, timezone='UTC') {
  return { title:'',phase,kind:'single',prompt:'',options:['',''],correct_index:0,presenter_notes:'',availability:phase==='during'?'manual':'scheduled',opens_at:'',closes_at:'',timezone,expected_revision:0 }
}
export function activityDraft(activity, timezone='UTC') {
  const saved=activity.config?.simple_draft||{}
  const zone=saved.timezone||timezone
  return {...blankDraft(activity.config?.simple_phase||'during',zone),...saved,title:activity.title,kind:activity.config?.simple_kind||'single',phase:activity.config?.simple_phase||'during',opens_at:localDateTime(saved.opens_at,zone),closes_at:localDateTime(saved.closes_at,zone),expected_revision:activity.config?.simple_revision||0}
}
export function draftPayload(draft) {
  const options=hasChoices(draft.kind)?draft.options:[]
  return {...draft,options,opens_at:dateTimeToISO(draft.opens_at,draft.timezone),closes_at:dateTimeToISO(draft.closes_at,draft.timezone)}
}
export function outputPatch(activity,scene,eventName) {
  if(scene==='join'&&activity?.type==='survey')return {scene,assigned_activity_id:null,settings:{discussion_mode:false,control_mode:'manual',follow_activity:false,auto_follow_program:false,event_name:eventName||'',title:activity.title,kicker:'Your experience matters',subtitle:'Scan the Live QR code, choose this survey and complete the five questions on your phone. Your responses are private.',workspace_feature_id:null,results_frozen:false,results_snapshot:null,results_question_id:null,results_question_ids:[]}}

  if(scene==='announcement'&&activity?.config?.discussion_only){
    return {scene,assigned_activity_id:null,settings:{control_mode:'manual',follow_activity:false,auto_follow_program:false,event_name:eventName||'',discussion_mode:true,kicker:'Let’s discuss',title:activity.title.split(' · ').slice(1).join(' · ')||activity.title,message:activity.config.simple_draft?.prompt||'',subtitle:activity.config.simple_draft?.presenter_notes||'',workspace_feature_id:null}}
  }

  const question=ACTIVITY_DISPLAY_SCENES.has(scene)?activity?.questions?.find(q=>q.status==='active'):null
  return { scene, assigned_activity_id: ACTIVITY_DISPLAY_SCENES.has(scene)?activity?.id||null:null,
    settings:{discussion_mode:false,control_mode:'manual',follow_activity:false,auto_follow_program:false,event_name:eventName||'',
      title:ACTIVITY_DISPLAY_SCENES.has(scene)?activity?.title||'':'',message:scene==='break'?'We’ll be right back.':'',workspace_feature_id:null,
      results_frozen:false,results_snapshot:null,results_question_id:question?.id||null,results_question_ids:question?[question.id]:[],results_mode:'current'} }
}
